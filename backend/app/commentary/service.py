from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.ai.commentary import (
    CommentaryProvider,
    CommentaryUnavailableError,
    build_fallback_commentary,
)
from app.models.ball import Ball
from app.models.commentary import BallCommentary
from app.models.match import Match
from app.schemas.ai import BallCommentaryResponse
from app.simulator.engine import format_overs
from app.websocket.broadcaster import RealtimeBroadcaster

logger = logging.getLogger(__name__)


def build_ball_facts(db: Session, ball: Ball, match: Match) -> dict[str, Any]:
    """Build strictly verified delivery context directly from persisted DB rows."""
    # Derive exact batting/bowling teams for the ball's innings (handles innings 1 vs 2 accurately).
    if ball.innings == 1:
        batting_team = match.team_a
        bowling_team = match.team_b
    else:
        batting_team = match.team_b
        bowling_team = match.team_a

    # Cumulative score strictly up to and including this delivery (ball.seq).
    # Explicit Python counting on boolean columns ensures 100% SQLite/PostgreSQL portability.
    rows = list(
        db.execute(
            select(Ball.total_runs_on_ball, Ball.is_wicket, Ball.is_legal).where(
                Ball.match_id == ball.match_id,
                Ball.match_round == ball.match_round,
                Ball.innings == ball.innings,
                Ball.seq <= ball.seq,
            )
        ).all()
    )
    score_runs = sum(int(r[0]) for r in rows)
    score_wickets = sum(1 for r in rows if r[1])
    legal_balls_count = sum(1 for r in rows if r[2])

    return {
        "match_id": ball.match_id,
        "seq": ball.seq,
        "match_round": ball.match_round,
        "innings": ball.innings,
        "batting_team": batting_team,
        "bowling_team": bowling_team,
        "over_number": ball.over_number,
        "ball_in_over": ball.ball_in_over,
        "over_label": f"{ball.over_number - 1}.{ball.ball_in_over}",
        "is_legal": ball.is_legal,
        "batter": ball.batter,
        "bowler": ball.bowler,
        "runs_off_bat": ball.runs_off_bat,
        "extras_type": ball.extras_type,
        "extras_runs": ball.extras_runs,
        "total_runs_on_ball": ball.total_runs_on_ball,
        "is_wicket": ball.is_wicket,
        "dismissal_type": ball.dismissal_type,
        "dismissed_batter": ball.dismissed_batter,
        "score_runs": score_runs,
        "score_wickets": score_wickets,
        "overs": format_overs(legal_balls_count),
    }


def build_commentary_ws_event(commentary: BallCommentaryResponse) -> dict[str, Any]:
    return {
        "type": "commentary",
        "seq": commentary.seq,
        "match_id": commentary.match_id,
        "commentary": commentary.model_dump(mode="json"),
    }


def get_commentary_by_match_seq(
    db: Session,
    match_id: str,
    seq: int,
) -> BallCommentary | None:
    stmt = select(BallCommentary).where(
        BallCommentary.match_id == match_id,
        BallCommentary.seq == seq,
    )
    return db.execute(stmt).scalar_one_or_none()


def get_commentary_since(
    db: Session,
    match_id: str,
    since_seq: int = 0,
    limit: int = 200,
) -> list[BallCommentary]:
    stmt = (
        select(BallCommentary)
        .where(BallCommentary.match_id == match_id, BallCommentary.seq > since_seq)
        .order_by(BallCommentary.seq.asc())
        .limit(limit)
    )
    return list(db.execute(stmt).scalars().all())


def _load_ball_and_facts(
    session_factory: sessionmaker,
    match_id: str,
    seq: int,
) -> tuple[BallCommentary | None, str | None, dict[str, Any] | None]:
    with session_factory() as db:
        existing = get_commentary_by_match_seq(db, match_id, seq)
        if existing is not None:
            return existing, None, None

        ball = db.execute(
            select(Ball).where(Ball.match_id == match_id, Ball.seq == seq)
        ).scalar_one_or_none()
        match = db.get(Match, match_id)
        if ball is None or match is None:
            return None, None, None

        facts = build_ball_facts(db, ball, match)
        return None, ball.id, facts


def _persist_commentary(
    session_factory: sessionmaker,
    *,
    match_id: str,
    ball_id: str,
    seq: int,
    text: str,
    source: str,
) -> tuple[BallCommentary, bool]:
    """Persist commentary once; returns `(row, created_new)`."""
    with session_factory() as db:
        row = BallCommentary(
            match_id=match_id,
            ball_id=ball_id,
            seq=seq,
            text=text,
            source=source,
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
        try:
            db.commit()
            db.refresh(row)
            return row, True
        except IntegrityError:
            db.rollback()
            existing = get_commentary_by_match_seq(db, match_id, seq)
            if existing is None:
                raise
            return existing, False


async def generate_and_store_commentary(
    *,
    session_factory: sessionmaker,
    match_id: str,
    seq: int,
    provider: CommentaryProvider,
    broadcaster: RealtimeBroadcaster | None = None,
) -> BallCommentary | None:
    """Generate and persist grounded commentary once for `(match_id, seq)`.

    - Never duplicates commentary for the same ball.
    - Releases DB session before calling the external AI provider.
    - Falls back transparently (`source="fallback"`) when AI is unavailable.
    - Commits before broadcasting the `type="commentary"` WebSocket event.
    """
    existing, ball_id, facts = await asyncio.to_thread(
        _load_ball_and_facts, session_factory, match_id, seq
    )
    if existing is not None:
        return existing
    if ball_id is None or facts is None:
        return None

    try:
        text = await provider.generate_commentary(facts)
        source = "gemini"
    except CommentaryUnavailableError:
        text = build_fallback_commentary(facts)
        source = "fallback"

    row, created_new = await asyncio.to_thread(
        _persist_commentary,
        session_factory,
        match_id=match_id,
        ball_id=ball_id,
        seq=seq,
        text=text,
        source=source,
    )

    if created_new and broadcaster is not None:
        response = BallCommentaryResponse.model_validate(row)
        broadcaster.publish(match_id, build_commentary_ws_event(response))

    return row


class CommentaryDispatcher:
    """Non-blocking background dispatcher scheduling commentary after ball commit."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker,
        provider: CommentaryProvider,
        broadcaster: RealtimeBroadcaster | None = None,
        max_concurrency: int = 4,
    ) -> None:
        self._session_factory = session_factory
        self._provider = provider
        self._broadcaster = broadcaster
        self._max_concurrency = max_concurrency
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._semaphore: asyncio.Semaphore | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            self._loop = loop
            self._semaphore = asyncio.Semaphore(self._max_concurrency)

    def schedule(self, match_id: str, seq: int) -> None:
        """Schedule commentary asynchronously without ever blocking the caller."""
        with self._lock:
            loop = self._loop
        if loop is None or loop.is_closed():
            return

        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None

        if running is loop:
            self._spawn_task(match_id, seq)
        else:
            loop.call_soon_threadsafe(self._spawn_task, match_id, seq)

    def _spawn_task(self, match_id: str, seq: int) -> None:
        task = asyncio.create_task(
            self._run_one(match_id, seq),
            name=f"commentary-{match_id}-{seq}",
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run_one(self, match_id: str, seq: int) -> None:
        semaphore = self._semaphore
        try:
            if semaphore is not None:
                async with semaphore:
                    await generate_and_store_commentary(
                        session_factory=self._session_factory,
                        match_id=match_id,
                        seq=seq,
                        provider=self._provider,
                        broadcaster=self._broadcaster,
                    )
            else:
                await generate_and_store_commentary(
                    session_factory=self._session_factory,
                    match_id=match_id,
                    seq=seq,
                    provider=self._provider,
                    broadcaster=self._broadcaster,
                )
        except Exception:
            logger.exception(
                "Background commentary failed for match='%s' seq=%d (simulator unaffected).",
                match_id,
                seq,
            )

    async def shutdown(self) -> None:
        pending = list(self._tasks)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._tasks.clear()
