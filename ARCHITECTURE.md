# KrikBuzz Live — Architecture

This document describes the system design, data model, correctness invariants, AI grounding strategy, security controls, and scaling path for KrikBuzz Live.

---

## 1. High-Level System Architecture

```mermaid
flowchart LR
    subgraph Client["React + Vite + TS Frontend"]
        UI["Scoreboard · Commentary · Predictions<br/>Leaderboard · Chat · Ask AI · Admin"]
        WSM["MatchWsManager<br/>(seq dedupe + backoff + replay)"]
    end

    subgraph Backend["FastAPI Backend (--workers 1)"]
        REST["REST API Routers"]
        AUTH["JWT + Live DB Role Guard"]
        WS["WS /ws?matchId&since"]
        BC["RealtimeBroadcaster<br/>(InMemoryBroadcaster)"]
        SIM["SimulatorWorker<br/>(1 ball / 3s, lease-locked)"]
        DISP["CommentaryDispatcher<br/>(async, bounded semaphore)"]
        AI["Modular AI Services<br/>(Gemini + Guardrails/Fallback)"]
    end

    subgraph DB["PostgreSQL (prod) / SQLite (dev)"]
        TABLES[("users · matches · balls<br/>simulator_leases · predictions<br/>chat_messages · rate_limit_events<br/>ball_commentaries")]
    end

    UI -->|HTTPS + Bearer JWT| REST
    REST --> AUTH
    REST --> TABLES
    REST --> AI
    WSM <--> WS
    WS -->|1. Subscribe first| BC
    WS -->|2. Replay seq > since| TABLES
    SIM -->|Atomic commit + settle| TABLES
    SIM -->|Publish after commit| BC
    SIM -.->|Fire-and-forget| DISP
    DISP --> AI
    DISP -->|Commit once + publish| TABLES
    DISP -.-> BC
```

---

## 2. Database Entities & Relationships

All schema changes are managed via Alembic migrations `0001` through `0005` using PostgreSQL-compatible SQLAlchemy 2.0 types (`String(36)` UUID keys, timezone-aware UTC timestamps, `JSON`, explicit `CHECK` constraints, and `UNIQUE` constraints).

```mermaid
erDiagram
    users ||--o{ predictions : submits
    users ||--o{ chat_messages : posts
    users ||--o{ rate_limit_events : logs
    matches ||--o{ balls : contains
    matches ||--|| simulator_leases : guarded_by
    matches ||--o{ predictions : scopes
    matches ||--o{ chat_messages : rooms
    matches ||--o{ ball_commentaries : narrates
    balls ||--o| ball_commentaries : explained_by
```

| Table | Role | Key Constraints / Indexes |
|---|---|---|
| `users` | Auth & server-enforced roles | `email` UNIQUE idx; `CHECK role IN ('fan', 'admin')` |
| `matches` | Match state & global `last_seq` cursor | `CHECK status, innings, max_overs, last_seq, total_runs, total_wickets, legal_balls` |
| `balls` | Append-only delivery ledger (source of truth) | `UNIQUE(match_id, seq)`; idx `(match_id, match_round, innings, over_number)` |
| `simulator_leases` | Single-worker heartbeat lease | PK `match_id`; `owner_id`, `heartbeat_at`, `expires_at` |
| `predictions` | Over-run predictions | `UNIQUE(match_id, user_id, match_round, innings, over_number)`; settlement & leaderboard indexes |
| `chat_messages` | Approved match-scoped chat only | idx `(match_id, created_at)` |
| `rate_limit_events` | Durable sliding-window limiter log | idx `(user_id, scope, created_at)` |
| `ball_commentaries` | Persisted commentary per ball | `UNIQUE(match_id, seq)`, `UNIQUE(ball_id)`; `CHECK source IN ('gemini', 'fallback', 'unavailable')` |

---

## 3. Ball Ledger & Cricket Scoring Invariants

- **Single source of truth**: Match scoreboards (`matches/service.py`), Ask-the-Match context (`ask/context.py`), and ball replay (`balls/service.py`) are derived directly from persisted `balls` rows—never from an in-memory list.
- **Global monotonic sequence (`seq`)**: `matches.last_seq` increments on every committed delivery and **never resets**, even when the always-live `demo` match finishes innings 2 and rolls into `match_round + 1`.
- **Delivery rules (`simulator/engine.py`)**:
  - **Legal runs (`0–6`)**: `is_legal=True`, increments `legal_balls`, batter runs & balls, bowler runs conceded & legal balls.
  - **Wide (`WD`)**: `is_legal=False`, `extras_runs >= 1`, does **not** increment `legal_balls` or batter balls faced; counts against bowler runs conceded and team total.
  - **No-ball (`NB`)**: `is_legal=False`, `extras_runs >= 1`, `runs_off_bat >= 0`, does **not** increment `legal_balls`; batter runs and ball faced apply; counts against bowler runs conceded and team total.
  - **Bye (`B`) / Leg-bye (`LB`)**: `is_legal=True`, adds to team total and extras breakdown; **not** charged to bowler runs conceded or batter runs.
  - **Wickets (`W`)**: increments `total_wickets` (and `legal_balls` per delivery legality), replaces dismissed batter unless all out (10 wickets).
  - **Overs format**: `f"{legal_balls // 6}.{legal_balls % 6}"` (e.g., 6 legal balls = `"1.0"`).
  - **Run rate**: `0.0` if `legal_balls == 0`, else `round((total_runs * 6) / legal_balls, 2)`.
  - **Strike rotation**: rotates on odd completed running runs (excluding penalty wide/no-ball run) and again at the end of every completed over.

---

## 4. Simulator Lifecycle & Single-Worker Safety

- Runs inside FastAPI `lifespan` (`SimulatorWorker`), completely independent of website traffic or WebSocket clients.
- Uses a per-delivery local RNG (`random.Random(f"{match_seed}:{next_seq}")`) so restarts never corrupt global randomness or alter future deliveries.
- **Locking strategy (`simulator/locking.py`)**:
  - **PostgreSQL**: Dedicated session holding `pg_try_advisory_lock(blake2b_int64("krikbuzz-sim:<match_id>"))` (auto-released by Postgres on process crash) plus `simulator_leases` upsert for observability.
  - **SQLite**: Atomic `INSERT ... ON CONFLICT ... DO UPDATE ... WHERE` lease upsert + in-process `asyncio.Lock` registry.
- **Atomic commit before publish**: Inside `generate_and_commit_ball()`, the match row is locked (`FOR UPDATE` on Postgres; atomic `UPDATE` touch on SQLite), lease ownership is verified, the `Ball` is flushed, any completed-over predictions are settled/voided, **`db.commit()` completes**, and *only then* is `on_ball_committed` invoked to publish WebSocket events and schedule async commentary.

---

## 5. WebSocket Broadcasting & Zero-Gap Replay

Endpoint: `WS /ws?matchId={id}&since={seq}`.

1. Validate `matchId` (exists) and `since` (non-negative integer); reject invalid requests with code `1008`.
2. **Subscribe first**: Register a bounded `asyncio.Queue` (`WS_CLIENT_QUEUE_SIZE`, default `128`) scoped strictly to `match_id` *before* querying the database.
3. **Replay second**: Stream persisted balls (`seq > since ORDER BY seq ASC`) in batches (`WS_REPLAY_BATCH_SIZE`, default `200`), releasing DB sessions between batches. No live events are emitted until replay finishes.
4. **Overflow recovery (zero silent drops)**: On `QueueFull`, the subscription sets `overflowed=True` and signals `overflow_event`. The handler drains stale items and runs a fresh DB catch-up pass from `last_sent_seq`. After 3 consecutive overflows on a stuck client, it closes with code `1013` so the client reconnects with its last `seq`.
5. **Drain, sort, and deduplicate**: Buffered ball events are sorted ascending by `seq`; any `seq <= last_sent_seq` is discarded.
6. **Gap detection**: If a live ball arrives with `seq > last_sent_seq + 1`, the handler fetches `(last_sent_seq, seq - 1)` from the DB before emitting `seq`.
7. **Cleanup**: Disconnect watcher tasks are cancelled/awaited and `broadcaster.unsubscribe()` runs inside `finally:`.
8. **Frontend (`MatchWsManager`)**: Tracks `lastSeq` monotonically, deduplicates by `seq` (and `message.id` for chat), refuses to replace newer state with older snapshots, reconnects with exponential backoff (`1s → 15s`), and triggers paged REST replay catch-up (`GET /api/matches/{id}/balls?since={lastSeq}`).

---

## 6. Predictions, Locking & Settlement

- Buckets: `0-5` (`0`), `6-10` (`1`), `11+` (`2`).
- Scoring: distance `0` → **`10` pts** (exact), distance `1` → **`3` pts** (adjacent), distance `2` → **`0` pts**.
- **Locking**: Acquires a match-row lock inside a DB transaction; rejects with `409 Conflict` if the match is completed, `innings < match.innings`, or **any** delivery already exists in `balls` for `(match_id, match_round, innings, over_number)` (including wides and no-balls).
- **Uniqueness**: `UNIQUE(match_id, user_id, match_round, innings, over_number)` guarantees at most one prediction per user per over even under concurrent submissions.
- **Settlement & Voiding**: Runs atomically inside `generate_and_commit_ball()` after `db.flush()` and before `db.commit()`. Completed overs sum `total_runs_on_ball` (including all extras). Abandoned partial overs or unstarted future overs when an innings ends are marked `status='void'` (`points=None`).
- **Leaderboard**: Aggregated via SQL over `status='settled'` rows with deterministic order (`points DESC`, `exact_hits DESC`, `adjacent_hits DESC`, `LOWER(name) ASC`, `user_id ASC`) and standard competition ranking (`1, 1, 3`).

---

## 7. Chat Rate Limiting & Fail-Closed Moderation

- **Rate limit (5 msgs / 10s per user)**: Serialized per user via DB row lock (`SELECT ... FOR UPDATE` on Postgres; no-op `UPDATE` write lock on SQLite). Records attempts in `rate_limit_events` (so abusive spam still consumes quota) and commits **immediately before calling Gemini**, ensuring external AI latency never holds DB locks or blocks the simulator/WebSockets.
- **Moderation pipeline**:
  1. Local deterministic regex safety filter (violent threats, hate/slurs, abuse, explicit content) → `422` immediately without calling Gemini.
  2. Gemini REST API (`x-goog-api-key` header) → `422` if disallowed.
  3. On timeout/error/missing key:
     - `strict` (default, mandatory in `production`) → **`503 Service Unavailable`** (fail closed).
     - `local_only` (forbidden in `production`, dev/test only) → allows messages passing the local filter with startup warning.
- Only approved messages are stored in `chat_messages` and broadcast over WebSocket.

---

## 8. Grounded AI Commentary & Ask the Match

- **Commentary (`CommentaryDispatcher`)**: Runs asynchronously after ball commit & `type="ball"` broadcast (bounded `asyncio.Semaphore(4)`). Checks DB first and guards persistence with `UNIQUE(match_id, seq)` + `UNIQUE(ball_id)` to prevent duplicate rows. Sends verified cumulative facts to Gemini; on failure/missing key, transparently persists a factual fallback tagged `source="fallback"`.
- **Ask the Match (`POST /api/matches/{id}/ask`)**: Requires JWT (`401`). Pre-LLM guardrails block obvious prompt-injection attempts and unsupported topics (`weather`, `pitch report`, `career average`, `who will win`) without calling Gemini. Verified DB context (`ask/context.py`) is wrapped in `<VERIFIED_MATCH_DATA>` tags separate from `<USER_QUESTION>`. Missing key, timeout, HTTP error, or malformed response returns a sanitized `503`.

---

## 9. Security Controls

- `bcrypt` password hashing (per-user salt, rejects >72 UTF-8 byte passwords cleanly instead of silent truncation).
- JWT (`HS256` allowlisted on decode, required `sub`/`exp`); production startup fails if `JWT_SECRET` is weak/missing/`< 32` chars.
- Live DB role verification on every protected route (role revocation takes effect immediately).
- Strict CORS origin allowlist (`GET`, `POST`, `OPTIONS`; `Authorization`, `Content-Type`; forbids `*` in production).
- Security headers middleware (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`).
- Global unhandled exception handler returning generic `{"detail": "Internal server error."}` without tracebacks.
- `GEMINI_API_KEY` sent strictly via `x-goog-api-key` header (never in URLs, logs, or responses).
- Open-redirect guard on frontend post-login `from` navigation.

---

## 10. Deployment Topology & Known Limitations

- **Recommended topology**: Managed PostgreSQL + **always-on** single-worker FastAPI service (`--workers 1`) + static React frontend (`vercel.json` / `netlify.toml` / Render static site with SPA rewrites).
- **Horizontal scaling path**: `RealtimeBroadcaster` is abstracted behind a Python `Protocol`. Replacing `InMemoryBroadcaster` with a `RedisPubSubBroadcaster` (Phase 9) enables multi-instance WebSocket fan-out alongside PostgreSQL advisory locks.
- **Current environment limitations**:
  - Local verification ran on **SQLite** (no `psql` or `docker` installed locally). PostgreSQL advisory locks, `SELECT ... FOR UPDATE`, and live Postgres Alembic execution remain unverified until deployed against a real PostgreSQL instance.
  - Live **Gemini API** calls were tested with mocked `httpx.MockTransport` responses locally (no `GEMINI_API_KEY` configured in this environment).
  - JWT is stored in `localStorage` on the frontend for cross-origin static hosting; `HttpOnly` SameSite cookies would further harden against XSS.
  - `rate_limit_events` grows over time; add a scheduled cleanup job (`DELETE WHERE created_at < now() - interval '1 hour'`) for long-running high-traffic deployments.
  - `npm audit` reports advisories in `react-router` v6 (mitigated in-app against open redirects via `from` validation; major v7 upgrade deferred to avoid breaking changes) and dev-only Vitest/esbuild tooling.
