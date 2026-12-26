from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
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

EXTRAS_TYPES = ("WD", "NB", "B", "LB")


class Ball(Base):
    """Append-only delivery ledger serving as the source of truth for a match."""

    __tablename__ = "balls"
    __table_args__ = (
        UniqueConstraint("match_id", "seq", name="uq_balls_match_seq"),
        Index(
            "ix_balls_match_round_innings_over",
            "match_id",
            "match_round",
            "innings",
            "over_number",
        ),
        CheckConstraint("seq >= 1", name="ck_balls_seq_positive"),
        CheckConstraint("innings IN (1, 2)", name="ck_balls_innings"),
        CheckConstraint("over_number >= 1", name="ck_balls_over_positive"),
        CheckConstraint("ball_in_over >= 1 AND ball_in_over <= 6", name="ck_balls_ball_in_over"),
        CheckConstraint("runs_off_bat >= 0", name="ck_balls_runs_off_bat"),
        CheckConstraint("extras_runs >= 0", name="ck_balls_extras_runs"),
        CheckConstraint("total_runs_on_ball >= 0", name="ck_balls_total_runs"),
        CheckConstraint(
            "extras_type IS NULL OR extras_type IN ('WD', 'NB', 'B', 'LB')",
            name="ck_balls_extras_type",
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
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    match_round: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    innings: Mapped[int] = mapped_column(Integer, nullable=False)
    over_number: Mapped[int] = mapped_column(Integer, nullable=False)
    ball_in_over: Mapped[int] = mapped_column(Integer, nullable=False)
    is_legal: Mapped[bool] = mapped_column(Boolean, nullable=False)

    batter: Mapped[str] = mapped_column(String(64), nullable=False)
    bowler: Mapped[str] = mapped_column(String(64), nullable=False)

    runs_off_bat: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extras_type: Mapped[str | None] = mapped_column(String(4), nullable=True)
    extras_runs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_runs_on_ball: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    is_wicket: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dismissal_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dismissed_batter: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
