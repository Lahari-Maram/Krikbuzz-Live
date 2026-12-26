from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.ball import Ball
from app.models.match import Match
from app.predictions.service import settle_predictions_after_delivery
from app.simulator.engine import DeliveryOutcome, apply_delivery
from app.simulator.generator import next_deterministic_outcome
from app.simulator.locking import SimulatorLeaseGuard

OnBallCommittedCallback = Callable[[Ball, Match], None]


class MatchNotFoundError(Exception):
    """Raised when attempting to simulate a match that does not exist."""


class LeaseLostError(Exception):
    """Raised when a background simulator attempts to write without holding a valid lease."""


def _lock_match_row(db: Session, match_id: str) -> Match | None:
    """Lock the match row before reading `last_seq` and applying the next delivery.

    - PostgreSQL: `SELECT ... FOR UPDATE` row-level exclusive lock.
    - SQLite: touch `updated_at` via an `UPDATE` statement first to immediately acquire
      SQLite's RESERVED write lock before reading the row snapshot.
    """
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect == "postgresql":
        stmt = select(Match).where(Match.id == match_id).with_for_update()
        return db.execute(stmt).scalar_one_or_none()

    touch_result = db.execute(
        update(Match)
        .where(Match.id == match_id)
        .values(updated_at=datetime.now(timezone.utc))
    )
    if touch_result.rowcount == 0:
        return None
    stmt = select(Match).where(Match.id == match_id).execution_options(populate_existing=True)
    return db.execute(stmt).scalar_one_or_none()


def generate_and_commit_ball(
    db: Session,
    match_id: str,
    *,
    outcome: DeliveryOutcome | None = None,
    lease_guard: SimulatorLeaseGuard | None = None,
    demo_match_id: str = "demo",
    on_ball_committed: OnBallCommittedCallback | None = None,
) -> tuple[Ball, Match]:
    """Generate, apply, and atomically commit the next delivery for `match_id`.

    Strictly commits the database transaction BEFORE invoking `on_ball_committed`,
    guaranteeing any future WebSocket publisher only emits persisted deliveries.
    """
    match = _lock_match_row(db, match_id)
    if match is None:
        db.rollback()
        raise MatchNotFoundError(f"Match '{match_id}' not found.")

    if lease_guard is not None and not lease_guard.is_owned_in_session(db):
        db.rollback()
        raise LeaseLostError(f"Simulator lease for match '{match_id}' is no longer owned.")

    chosen_outcome = (
        outcome
        if outcome is not None
        else next_deterministic_outcome(match.rng_seed or 0, match.last_seq + 1)
    )

    transition = apply_delivery(
        match,
        chosen_outcome,
        auto_restart_demo=True,
        demo_match_id=demo_match_id,
    )
    match.updated_at = datetime.now(timezone.utc)
    db.add(transition.ball)
    # Flush so SQL SUM() inside prediction settlement sees the delivery just added.
    db.flush()

    if transition.over_completed or transition.innings_ended:
        settle_predictions_after_delivery(
            db,
            transition.ball,
            over_completed=transition.over_completed,
            innings_ended=transition.innings_ended,
            round_rolled=transition.round_rolled,
        )

    # Commit MUST complete before any event callback / broadcaster runs.
    db.commit()
    db.refresh(transition.ball)
    db.refresh(match)

    if on_ball_committed is not None:
        on_ball_committed(transition.ball, match)

    return transition.ball, match
