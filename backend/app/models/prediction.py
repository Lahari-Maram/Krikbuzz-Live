from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

PREDICTION_BUCKETS = ("0-5", "6-10", "11+")
PREDICTION_STATUSES = ("pending", "settled", "void")


class Prediction(Base):
    """Fan prediction for total runs scored in a specific over."""

    __tablename__ = "predictions"
    __table_args__ = (
        UniqueConstraint(
            "match_id",
            "user_id",
            "match_round",
            "innings",
            "over_number",
            name="uq_predictions_user_over",
        ),
        Index(
            "ix_predictions_settlement_lookup",
            "match_id",
            "match_round",
            "innings",
            "over_number",
            "status",
        ),
        Index("ix_predictions_leaderboard", "match_id", "status", "user_id"),
        CheckConstraint("innings IN (1, 2)", name="ck_predictions_innings"),
        CheckConstraint("over_number >= 1", name="ck_predictions_over_positive"),
        CheckConstraint(
            "bucket IN ('0-5', '6-10', '11+')",
            name="ck_predictions_bucket",
        ),
        CheckConstraint(
            "actual_runs IS NULL OR actual_runs >= 0",
            name="ck_predictions_actual_runs",
        ),
        CheckConstraint(
            "points IS NULL OR points IN (0, 3, 10)",
            name="ck_predictions_points",
        ),
        CheckConstraint(
            "status IN ('pending', 'settled', 'void')",
            name="ck_predictions_status",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    match_round: Mapped[int] = mapped_column(Integer, nullable=False)
    innings: Mapped[int] = mapped_column(Integer, nullable=False)
    over_number: Mapped[int] = mapped_column(Integer, nullable=False)
    bucket: Mapped[str] = mapped_column(String(8), nullable=False)

    actual_runs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    points: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    settled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
