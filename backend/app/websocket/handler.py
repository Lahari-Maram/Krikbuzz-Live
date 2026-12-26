from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy.orm import sessionmaker

from app.balls.service import get_balls_since
from app.matches.service import get_match_by_id
from app.websocket.broadcaster import RealtimeBroadcaster, Subscription
from app.websocket.events import build_ball_event

logger = logging.getLogger(__name__)

WS_CLOSE_POLICY_VIOLATION = 1008
WS_CLOSE_INTERNAL_ERROR = 1011
WS_CLOSE_TRY_AGAIN_LATER = 1013

# Optional async hook invoked between replay batches (used for deterministic race tests).
ReplayHook = Callable[[int], Awaitable[None]]


def parse_since_cursor(raw_since: str | None) -> int:
    """Parse and validate the `since` query parameter as a non-negative integer."""
    if raw_since is None or raw_since.strip() == "":
        return 0
    cleaned = raw_since.strip()
    if not cleaned.isdigit():
        raise ValueError("Query parameter 'since' must be a non-negative integer.")
    return int(cleaned)


async def _replay_from_db(
    websocket: WebSocket,
    session_factory: sessionmaker,
    match_id: str,
    last_sent_seq: int,
    *,
    batch_size: int = 200,
    max_seq: int | None = None,
    after_batch_hook: ReplayHook | None = None,
) -> int:
    """Stream persisted balls with `seq > last_sent_seq` in strictly ascending order."""
    cursor = last_sent_seq
    while True:
        balls = await asyncio.to_thread(
            _fetch_batch, session_factory, match_id, cursor, batch_size
        )
        if not balls:
            break

        for ball in balls:
            if max_seq is not None and ball.seq > max_seq:
                return cursor
            if ball.seq <= cursor:
                continue
            await websocket.send_json(build_ball_event(ball))
            cursor = ball.seq

        if after_batch_hook is not None:
            await after_batch_hook(cursor)

        if len(balls) < batch_size:
            break

    return cursor


def _fetch_batch(
    session_factory: sessionmaker,
    match_id: str,
    since_seq: int,
    limit: int,
):
    with session_factory() as db:
        return get_balls_since(db, match_id=match_id, since_seq=since_seq, limit=limit)


def _match_exists(session_factory: sessionmaker, match_id: str) -> bool:
    with session_factory() as db:
        return get_match_by_id(db, match_id) is not None


async def _watch_client_disconnect(websocket: WebSocket) -> None:
    """Block until the client disconnects or closes the WebSocket."""
    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                return
    except WebSocketDisconnect:
        return


async def _process_event(
    websocket: WebSocket,
    session_factory: sessionmaker,
    match_id: str,
    event: dict[str, Any],
    last_sent_seq: int,
    *,
    batch_size: int,
) -> int:
    """Deliver a single live/buffered event, deduplicating and filling any sequence gaps."""
    event_type = event.get("type")
    if event_type != "ball":
        await websocket.send_json(event)
        return last_sent_seq

    raw_seq = event.get("seq")
    if not isinstance(raw_seq, int):
        logger.warning("Ignoring malformed ball event without integer seq: %r", event)
        return last_sent_seq

    if raw_seq <= last_sent_seq:
        # Already delivered during replay or earlier catch-up (deduplicated).
        return last_sent_seq

    if raw_seq > last_sent_seq + 1:
        # Gap detected between cursor and live event -> catch up strictly from DB first.
        last_sent_seq = await _replay_from_db(
            websocket,
            session_factory,
            match_id,
            last_sent_seq,
            batch_size=batch_size,
            max_seq=raw_seq - 1,
        )
        if last_sent_seq < raw_seq - 1:
            raise RuntimeError(
                f"Unrecoverable sequence gap for match '{match_id}': "
                f"expected seq {last_sent_seq + 1} before {raw_seq}."
            )

    await websocket.send_json(event)
    return raw_seq


async def _catch_up_after_overflow(
    websocket: WebSocket,
    session_factory: sessionmaker,
    subscription: Subscription,
    match_id: str,
    last_sent_seq: int,
    *,
    batch_size: int,
    max_overflow_retries: int = 3,
) -> int:
    """Recover from bounded queue overflow using persisted DB history (zero lost events)."""
    retries = 0
    while subscription.overflowed:
        retries += 1
        if retries > max_overflow_retries:
            await websocket.close(
                code=WS_CLOSE_TRY_AGAIN_LATER,
                reason="Client too slow; reconnect with last received seq.",
            )
            raise WebSocketDisconnect(code=WS_CLOSE_TRY_AGAIN_LATER)

        subscription.clear_overflow()
        # Discard stale queued items before reading fresh ordered history from DB.
        subscription.drain_nowait()
        last_sent_seq = await _replay_from_db(
            websocket,
            session_factory,
            match_id,
            last_sent_seq,
            batch_size=batch_size,
        )
    return last_sent_seq


async def handle_match_websocket(
    websocket: WebSocket,
    *,
    match_id: str | None,
    raw_since: str | None,
    session_factory: sessionmaker,
    broadcaster: RealtimeBroadcaster,
    replay_batch_size: int = 200,
    max_overflow_retries: int = 3,
    after_replay_batch_hook: ReplayHook | None = None,
) -> None:
    """Manage a single `/ws?matchId=...&since=...` client with guaranteed ordering.

    Protocol:
    1. Validate `matchId`, `since`, and match existence.
    2. Accept socket and SUBSCRIBE FIRST (before querying DB) so no concurrent commit is lost.
    3. Replay all persisted balls with `seq > since` in strictly ascending order.
    4. If bounded queue overflowed during replay, catch up directly from DB.
    5. Drain buffered live events in ascending order, deduplicating by `seq`.
    6. Stream live events with gap detection and overflow recovery until disconnect.
    7. Always unsubscribe and cancel helper tasks in `finally`.
    """
    cleaned_match_id = (match_id or "").strip()
    if not cleaned_match_id:
        await websocket.close(
            code=WS_CLOSE_POLICY_VIOLATION,
            reason="Missing or empty matchId.",
        )
        return

    try:
        since_seq = parse_since_cursor(raw_since)
    except ValueError as exc:
        await websocket.close(code=WS_CLOSE_POLICY_VIOLATION, reason=str(exc))
        return

    exists = await asyncio.to_thread(_match_exists, session_factory, cleaned_match_id)
    if not exists:
        await websocket.close(
            code=WS_CLOSE_POLICY_VIOLATION,
            reason=f"Match '{cleaned_match_id}' not found.",
        )
        return

    await websocket.accept()

    # Step 2: Subscribe BEFORE historical replay so concurrent commits are buffered.
    subscription = broadcaster.subscribe(cleaned_match_id)
    disconnect_task: asyncio.Task[None] | None = None
    last_sent_seq = since_seq

    try:
        # Step 3: Replay historical balls in ascending order before ANY live delivery.
        last_sent_seq = await _replay_from_db(
            websocket,
            session_factory,
            cleaned_match_id,
            last_sent_seq,
            batch_size=replay_batch_size,
            after_batch_hook=after_replay_batch_hook,
        )

        # Step 4: Recover if bounded queue overflowed during replay.
        if subscription.overflowed:
            last_sent_seq = await _catch_up_after_overflow(
                websocket,
                session_factory,
                subscription,
                cleaned_match_id,
                last_sent_seq,
                batch_size=replay_batch_size,
                max_overflow_retries=max_overflow_retries,
            )

        # Step 5: Drain buffered events, sorting ball events in ascending seq order,
        # and deduplicating any overlap with replay.
        buffered = subscription.drain_nowait()
        buffered_balls = sorted(
            (e for e in buffered if e.get("type") == "ball" and isinstance(e.get("seq"), int)),
            key=lambda e: int(e["seq"]),
        )
        buffered_others = [e for e in buffered if e.get("type") != "ball"]
        for event in buffered_balls + buffered_others:
            last_sent_seq = await _process_event(
                websocket,
                session_factory,
                cleaned_match_id,
                event,
                last_sent_seq,
                batch_size=replay_batch_size,
            )

        # Step 6: Continuous live streaming loop with prompt disconnect detection.
        disconnect_task = asyncio.create_task(
            _watch_client_disconnect(websocket),
            name=f"ws-disconnect-{cleaned_match_id}",
        )

        while True:
            if subscription.overflowed:
                last_sent_seq = await _catch_up_after_overflow(
                    websocket,
                    session_factory,
                    subscription,
                    cleaned_match_id,
                    last_sent_seq,
                    batch_size=replay_batch_size,
                    max_overflow_retries=max_overflow_retries,
                )
                continue

            queue_task = asyncio.create_task(subscription.queue.get())
            overflow_task = asyncio.create_task(subscription.overflow_event.wait())
            done, pending = await asyncio.wait(
                {queue_task, overflow_task, disconnect_task},
                return_when=asyncio.FIRST_COMPLETED,
            )

            to_cancel = [task for task in pending if task is not disconnect_task]
            for task in to_cancel:
                task.cancel()
            if to_cancel:
                await asyncio.gather(*to_cancel, return_exceptions=True)

            if disconnect_task in done:
                break

            if overflow_task in done and subscription.overflowed:
                last_sent_seq = await _catch_up_after_overflow(
                    websocket,
                    session_factory,
                    subscription,
                    cleaned_match_id,
                    last_sent_seq,
                    batch_size=replay_batch_size,
                    max_overflow_retries=max_overflow_retries,
                )
                continue

            if queue_task in done:
                event = queue_task.result()
                last_sent_seq = await _process_event(
                    websocket,
                    session_factory,
                    cleaned_match_id,
                    event,
                    last_sent_seq,
                    batch_size=replay_batch_size,
                )
    except WebSocketDisconnect:
        logger.debug("WebSocket client disconnected from match '%s'.", cleaned_match_id)
    except RuntimeError as exc:
        logger.error("WebSocket sequence error on match '%s': %s", cleaned_match_id, exc)
        try:
            await websocket.close(
                code=WS_CLOSE_INTERNAL_ERROR,
                reason="Sequence gap detected; please reconnect.",
            )
        except Exception:
            pass
    finally:
        if disconnect_task is not None and not disconnect_task.done():
            disconnect_task.cancel()
            try:
                await disconnect_task
            except (asyncio.CancelledError, Exception):
                pass
        broadcaster.unsubscribe(subscription)
