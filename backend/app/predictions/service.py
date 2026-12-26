from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.ball import Ball
from app.models.match import Match
from app.models.prediction import Prediction
from app.predictions.scoring import score_prediction


class PredictionMatchNotFoundError(Exception):
    """Raised when predicting on a match that does not exist."""


class PredictionLockedError(Exception):
    """Raised when predicting a completed match, past innings, or started over."""


class InvalidPredictionError(Exception):
    """Raised when prediction parameters violate match boundaries."""


class DuplicatePredictionError(Exception):
    """Raised when the user already submitted a prediction for that over."""


def _lock_match_row(db: Session, match_id: str) -> Match | None:
    """Acquire a match-level write lock before checking over-start lock state."""
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect == "postgresql":
        stmt = select(Match).where(Match.id == match_id).with_for_update()
        return db.execute(stmt).scalar_one_or_none()

    touch = db.execute(
        update(Match)
        .where(Match.id == match_id)
        .values(updated_at=datetime.now(timezone.utc))
    )
    if touch.rowcount == 0:
        return None
    stmt = (
        select(Match)
        .where(Match.id == match_id)
        .execution_options(populate_existing=True)
    )
    return db.execute(stmt).scalar_one_or_none()


def create_prediction(
    db: Session,
    *,
    match_id: str,
    user_id: str,
    innings: int,
    over_number: int,
    bucket: str,
) -> Prediction:
    """Create a pending prediction inside a locked transaction.

    Rules enforced atomically against the DB:
    - Rejects unknown matches (404), completed matches (409), past innings (409).
    - Rejects overs outside 1..match.max_overs (422).
    - Locks immediately once ANY delivery (including WD or NB) exists for that
      `(match_id, match_round, innings, over_number)` (409).
    - Enforces uniqueness via DB unique constraint `uq_predictions_user_over` (409).
    """
    match = _lock_match_row(db, match_id)
    if match is None:
        db.rollback()
        raise PredictionMatchNotFoundError(f"Match '{match_id}' not found.")

    if match.status == "completed":
        db.rollback()
        raise PredictionLockedError("Predictions are closed for completed matches.")

    if over_number < 1 or over_number > match.max_overs:
        db.rollback()
        raise InvalidPredictionError(
            f"Over must be between 1 and {match.max_overs} for match '{match_id}'."
        )

    if innings < match.innings:
        db.rollback()
        raise PredictionLockedError(
            f"Predictions are locked for completed innings {innings}."
        )

    # Check whether ANY delivery (legal, wide, no-ball, bye, leg-bye, wicket) has started this over.
    started_ball_id = db.execute(
        select(Ball.id)
        .where(
            Ball.match_id == match_id,
            Ball.match_round == match.match_round,
            Ball.innings == innings,
            Ball.over_number == over_number,
        )
        .limit(1)
    ).scalar_one_or_none()
    if started_ball_id is not None:
        db.rollback()
        raise PredictionLockedError(
            f"Predictions are locked for innings {innings}, over {over_number} (over has already started)."
        )

    # Defense in depth: reject if match has already completed this over.
    if innings == match.innings and over_number <= (match.legal_balls // 6):
        db.rollback()
        raise PredictionLockedError(
            f"Predictions are locked for innings {innings}, over {over_number} (over already completed)."
        )

    prediction = Prediction(
        match_id=match_id,
        user_id=user_id,
        match_round=match.match_round,
        innings=innings,
        over_number=over_number,
        bucket=bucket,
        status="pending",
    )
    db.add(prediction)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicatePredictionError(
            f"You have already predicted innings {innings}, over {over_number} in this match."
        ) from exc

    db.refresh(prediction)
    return prediction


def settle_predictions_after_delivery(
    db: Session,
    ball: Ball,
    *,
    over_completed: bool,
    innings_ended: bool,
    round_rolled: bool,
) -> tuple[int, int]:
    """Settle completed-over predictions and void abandoned/unstarted overs in-transaction.

    Caller MUST call `db.flush()` after adding `ball` so `SUM(total_runs_on_ball)` includes
    the delivery that just completed the over.

    Returns `(settled_count, voided_count)`.
    """
    now = datetime.now(timezone.utc)
    settled_count = 0
    voided_count = 0

    if over_completed:
        actual_runs = int(
            db.execute(
                select(func.coalesce(func.sum(Ball.total_runs_on_ball), 0)).where(
                    Ball.match_id == ball.match_id,
                    Ball.match_round == ball.match_round,
                    Ball.innings == ball.innings,
                    Ball.over_number == ball.over_number,
                )
            ).scalar_one()
        )
        pending_for_over = list(
            db.execute(
                select(Prediction).where(
                    Prediction.match_id == ball.match_id,
                    Prediction.match_round == ball.match_round,
                    Prediction.innings == ball.innings,
                    Prediction.over_number == ball.over_number,
                    Prediction.status == "pending",
                )
            )
            .scalars()
            .all()
        )
        for pred in pending_for_over:
            pred.actual_runs = actual_runs
            pred.points = score_prediction(pred.bucket, actual_runs)
            pred.status = "settled"
            pred.settled_at = now
            settled_count += 1

    if innings_ended:
        # Void any remaining pending predictions for this innings (abandoned partial over
        # or future overs that will never begin).
        void_conditions = [
            Prediction.match_id == ball.match_id,
            Prediction.match_round == ball.match_round,
            Prediction.status == "pending",
        ]
        if not round_rolled:
            void_conditions.append(Prediction.innings == ball.innings)

        remaining = list(
            db.execute(select(Prediction).where(*void_conditions)).scalars().all()
        )
        for pred in remaining:
            pred.actual_runs = None
            pred.points = None
            pred.status = "void"
            pred.settled_at = now
            voided_count += 1

    return settled_count, voided_count
