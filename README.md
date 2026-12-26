# KrikBuzz Live

Real-time cricket match centre with a persistent sequenced delivery ledger, zero-gap WebSocket replay, over-run predictions & leaderboard, moderated fan chat, grounded AI ball commentary, and **Ask the Match**.

---

## Features

- **Authentication & Server-Side Roles (`M1`)**: Bcrypt password hashing, JWT Bearer auth, forced `fan` role on signup, server-side admin seeding via env vars, and live DB role checks on protected routes.
- **Always-Live Cricket Simulator (`M2`)**: Deterministic delivery generator running continuously (default: 1 ball every 3s) independently of browser traffic, persisting every ball with a strictly increasing global `seq` across rounds, handling wides (`WD`), no-balls (`NB`), byes (`B`), leg-byes (`LB`), wickets, strike rotation, overs, and run rate.
- **Real-Time WebSocket & Reconnect Replay (`M3`)**: `WS /ws?matchId={id}&since={seq}` with write-before-publish, subscribe-first buffering, ascending DB replay, sequence deduplication, gap catch-up, bounded per-client queue overflow recovery, and full disconnect cleanup.
- **Predictions & Leaderboard (`M4`)**: `0-5`, `6-10`, and `11+` over buckets locked immediately on the first delivery (including `WD`/`NB`), unique DB constraint preventing duplicates, atomic over-end settlement (10 exact / 3 adjacent / 0 wrong pts, including all extras), voiding for abandoned/unstarted overs, and deterministic competition ranking.
- **Fan Chat, Rate Limiting & Safe Moderation (`M5`)**: Durable DB-backed sliding-window rate limit (5 messages / 10 seconds per user), local safety filter + Gemini moderation, fail-closed `strict` mode (`503` when AI unavailable; required in production), and match-scoped WebSocket broadcast of approved messages only.
- **Grounded AI Commentary & Ask the Match (`M6`)**: Non-blocking async commentary attached to `(match_id, seq)` with transparent `fallback` lines when Gemini is unavailable, plus authenticated `POST /api/matches/{id}/ask` grounded strictly in persisted DB match context with prompt-injection and unavailable-topic guardrails.
- **Responsive React Frontend (`M7`)**: Dark navy + emerald sports broadcast interface built with React, Vite, TypeScript, Tailwind CSS, React Router, and Lucide React.

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 18, Vite 6, TypeScript, Tailwind CSS 3, React Router 6, Lucide React, Vitest |
| **Backend** | Python 3.10+, FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic, `python-jose`, `bcrypt`, `httpx` |
| **Database** | PostgreSQL (production) / SQLite (local dev & automated tests) |
| **AI** | Gemini REST API (`x-goog-api-key` header) behind modular provider interfaces |
| **Realtime** | Native FastAPI WebSockets + bounded per-client queues (`RealtimeBroadcaster` protocol ready for Redis Pub/Sub) |

---

## Project Structure

```text
.
├── backend/
│   ├── alembic/                 # Migrations 0001..0005 (PostgreSQL & SQLite compatible)
│   ├── app/
│   │   ├── ai/                  # Modular Gemini providers (moderation, commentary, ask)
│   │   ├── api/                 # FastAPI routers (health, auth, matches, predictions, chat, commentary, ask, websocket)
│   │   ├── ask/                 # Verified DB context builder for Ask the Match
│   │   ├── auth/                # Auth services & FastAPI dependencies (get_current_user, require_admin)
│   │   ├── balls/               # Persisted ball ledger queries
│   │   ├── chat/                # Concurrent-safe DB rate limiter & chat persistence
│   │   ├── commentary/          # Non-blocking CommentaryDispatcher & persistence
│   │   ├── core/                # Pydantic settings validation, bcrypt, JWT
│   │   ├── database/            # SQLAlchemy engine & session factory
│   │   ├── leaderboard/         # SQL ranking & tie-break aggregation
│   │   ├── matches/             # Authoritative scoreboard computation from balls
│   │   ├── models/              # ORM models
│   │   ├── predictions/         # Scoring, locking, and atomic settlement
│   │   ├── schemas/             # Exact API request/response contracts
│   │   ├── simulator/           # Rules engine, deterministic RNG, lease locking, background worker
│   │   ├── users/               # User queries & env-driven admin seeder
│   │   ├── websocket/           # Broadcaster, event builders, subscribe-first WS handler
│   │   └── main.py              # App factory, CORS, security headers, lifespan
│   ├── tests/                   # 68 pytest tests (auth, rules, WS 50-client, predictions, chat, AI, headers)
│   ├── Dockerfile
│   ├── start.sh
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── api/                 # Typed REST client
│   │   ├── config/              # Env config (VITE_API_BASE_URL, VITE_WS_BASE_URL)
│   │   ├── context/             # AuthContext (JWT + live /api/auth/me check)
│   │   ├── hooks/               # useMatchStream (REST bootstrap + WS + reconnect replay)
│   │   ├── lib/                 # MatchWsManager, cricket formatting/merge helpers, Vitest tests
│   │   ├── components/          # Broadcast cards, controls, accessibility states
│   │   └── pages/               # Landing, Login, Signup, MatchCentre, Commentary, Predictions, Leaderboard, Chat, AskMatch
│   ├── vercel.json
│   ├── netlify.toml
│   ├── package.json
│   └── .env.example
├── render.yaml                  # Always-on Render Blueprint (Postgres + backend + static frontend)
├── docker-compose.yml           # Local Postgres 16 + backend verification stack
├── ARCHITECTURE.md
└── README.md
```

---

## Mandatory API Contract

| Method & Path | Auth | Request | Response |
|---|---|---|---|
| `GET /api/health` | Public | — | Exact `{"status": "ok"}` |
| `POST /api/auth/signup` | Public | `{email, password, name}` | `201` `{token, user}` (always `role="fan"`) |
| `POST /api/auth/login` | Public | `{email, password}` | `200` `{token, user}` |
| `GET /api/auth/me` | User | — | `200` `user` (live DB role) |
| `GET /api/matches` | Public | — | `200` `{matches: [...]}` |
| `GET /api/matches/{id}/balls?since={seq}&limit={n}` | Public | Query `since`, `limit` | `200` `{balls: [...]}` (ascending `seq`) |
| `WS /ws?matchId={id}&since={seq}` | Public | Query `matchId`, `since` | `type="ball"`, `type="commentary"`, `type="chat"` |
| `POST /api/matches/{id}/predictions` | User | `{innings, over, bucket}` | `201` prediction (`409` locked/duplicate) |
| `GET /api/matches/{id}/leaderboard` | Public | Query `limit` | `200` `{match_id, leaderboard: [...]}` |
| `GET /api/leaderboard` | Public | Query `matchId?`, `limit` | `200` `{match_id, leaderboard: [...]}` |
| `POST /api/matches/{id}/chat` | User | `{text}` | `201` message (`422` moderated, `429` rate limit, `503` AI outage in strict mode) |
| `GET /api/matches/{id}/chat` | Public | Query `limit` | `200` `{messages: [...]}` |
| `GET /api/matches/{id}/commentary?since={seq}&limit={n}` | Public | Query `since`, `limit` | `200` `{commentary: [...]}` |
| `POST /api/matches/{id}/ask` | User | `{question}` | `200` `{answer: "..."}` (`503` AI unavailable) |
| `POST /api/matches/{id}/simulate` | Admin | — | `200` `{ball, match}` (`401` unauth, `403` fan) |

---

## Local Setup & Running

### 1. Backend

```powershell
cd backend
Copy-Item .env.example .env

# Generate a strong JWT secret (recommended even in dev so tokens survive restarts)
python -c "import secrets; print(secrets.token_urlsafe(48))"
# Paste into JWT_SECRET in backend/.env

# Install dependencies (if using a fresh virtualenv)
pip install -r requirements.txt

# Apply database migrations (creates krikbuzz.db locally, or migrates PostgreSQL via DATABASE_URL)
alembic upgrade head

# Optional: seed an admin account by setting ADMIN_EMAIL and ADMIN_PASSWORD in .env, then:
python -m app.users.seed

# Start FastAPI + live 3-second simulator (single worker)
uvicorn app.main:app --reload --port 8000 --workers 1
```

> **Note on local chat without a Gemini key**: In `development`, `CHAT_MODERATION_FAIL_MODE` defaults to `strict` (returning `503` if `GEMINI_API_KEY` is blank). You may explicitly set `CHAT_MODERATION_FAIL_MODE=local_only` in local `.env` for offline testing. The app **refuses to start** if `local_only` is set when `APP_ENV=production`.

### 2. Frontend

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Open `http://localhost:5173`.

### 3. Optional: Local PostgreSQL via Docker Compose

```powershell
docker compose up --build
```

---

## Testing Commands

### Backend (`cd backend`)
```powershell
pytest -v
```

### Frontend (`cd frontend`)
```powershell
npm run typecheck
npm run test
npm run build
```

---

## Deployment Instructions

> **Important:** The live cricket simulator runs inside the FastAPI process independent of browser visits. Deploy the backend on **always-on hosting** (e.g., Render Starter, Railway, Fly.io, or a VM) — **not** scale-to-zero / serverless platforms. Run **`--workers 1`** until Redis Pub/Sub is added (Phase 9) so all WebSocket clients share the same broadcaster.

### Option A: Render Blueprint (`render.yaml`)
1. Push this repository to GitHub/GitLab (never commit `.env` or secrets).
2. In Render, choose **New → Blueprint** and select this repo.
3. Render provisions:
   - `krikbuzz-db` (managed PostgreSQL)
   - `krikbuzz-backend` (always-on Web Service running `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`)
   - `krikbuzz-frontend` (static site with SPA rewrite `/* -> /index.html`)
4. Configure dashboard environment secrets:
   - **Backend**: `CORS_ORIGINS=https://<frontend-domain>`, `GEMINI_API_KEY=<your-key>`, optional `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
   - **Frontend**: `VITE_API_BASE_URL=https://<backend-domain>`, `VITE_WS_BASE_URL=wss://<backend-domain>`.
5. Verify:
   - `GET https://<backend-domain>/api/health` returns exact `{"status": "ok"}`.
   - Open `https://<frontend-domain>/match/demo`, confirm `Live` badge and incrementing `#seq` every 3 seconds.

### Option B: Separate Hosts (e.g., Railway/Fly.io Backend + Vercel/Netlify Frontend)
- Backend deploys via [backend/Dockerfile](backend/Dockerfile) and [backend/start.sh](backend/start.sh).
- Frontend deploys directly with [frontend/vercel.json](frontend/vercel.json) or [frontend/netlify.toml](frontend/netlify.toml).

### Deployment URLs
- **Backend URL**: _Not yet deployed in this local environment (no hosting CLI/credentials configured)._
- **Frontend URL**: _Not yet deployed in this local environment._

### Environment Variables Summary

**Backend (`backend/.env.example`)**:
`APP_ENV`, `DATABASE_URL`, `JWT_SECRET`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES`, `CORS_ORIGINS`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `ADMIN_NAME`, `SIMULATOR_ENABLED`, `SIMULATOR_INTERVAL_SECONDS`, `SIMULATOR_LEASE_SECONDS`, `DEMO_MATCH_ID`, `WS_CLIENT_QUEUE_SIZE`, `WS_REPLAY_BATCH_SIZE`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_TIMEOUT_SECONDS`, `CHAT_MODERATION_FAIL_MODE`, `CHAT_RATE_LIMIT_MAX_MESSAGES`, `CHAT_RATE_LIMIT_WINDOW_SECONDS`, `CHAT_MAX_LENGTH`.

**Frontend (`frontend/.env.example`)**:
`VITE_API_BASE_URL`, `VITE_WS_BASE_URL`, `VITE_DEFAULT_MATCH_ID`.

---

## Known Security & Environment Notes

- No hardcoded credentials, JWT secrets, or Gemini API keys exist in the codebase.
- `GEMINI_API_KEY` is sent strictly in the `x-goog-api-key` header (never in URL query strings, logs, or responses).
- No pre-seeded public admin account is hardcoded; configure `ADMIN_EMAIL` / `ADMIN_PASSWORD` explicitly on your server.
