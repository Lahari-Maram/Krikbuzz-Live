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
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

COMMENTARY_SOURCES = ("gemini", "fallback", "unavailable")


class BallCommentary(Base):
    """Persistent commentary attached to a specific persisted ball and sequence."""

    __tablename__ = "ball_commentaries"
    __table_args__ = (
        UniqueConstraint("match_id", "seq", name="uq_ball_commentaries_match_seq"),
        UniqueConstraint("ball_id", name="uq_ball_commentaries_ball_id"),
        Index("ix_ball_commentaries_match_seq", "match_id", "seq"),
        CheckConstraint("seq >= 1", name="ck_ball_commentaries_seq_positive"),
        CheckConstraint(
            "source IN ('gemini', 'fallback', 'unavailable')",
            name="ck_ball_commentaries_source",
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
    ball_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("balls.id", ondelete="CASCADE"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
