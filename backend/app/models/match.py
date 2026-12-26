from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, CheckConstraint, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

MATCH_STATUSES = ("live", "paused", "completed")


class Match(Base):
    """Persistent match state and monotonic delivery sequence cursor."""

    __tablename__ = "matches"
    __table_args__ = (
        CheckConstraint(
            "status IN ('live', 'paused', 'completed')",
            name="ck_matches_status",
        ),
        CheckConstraint("innings IN (1, 2)", name="ck_matches_innings"),
        CheckConstraint("max_overs >= 1", name="ck_matches_max_overs"),
        CheckConstraint("last_seq >= 0", name="ck_matches_last_seq"),
        CheckConstraint("total_runs >= 0", name="ck_matches_total_runs"),
        CheckConstraint(
            "total_wickets >= 0 AND total_wickets <= 10",
            name="ck_matches_total_wickets",
        ),
        CheckConstraint("legal_balls >= 0", name="ck_matches_legal_balls"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    team_a: Mapped[str] = mapped_column(String(64), nullable=False)
    team_b: Mapped[str] = mapped_column(String(64), nullable=False)
    batting_team: Mapped[str] = mapped_column(String(64), nullable=False)
    bowling_team: Mapped[str] = mapped_column(String(64), nullable=False)
    team_a_players: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    team_b_players: Mapped[list[str]] = mapped_column(JSON, nullable=False)

    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="live",
        server_default="live",
    )
    match_round: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    innings: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    max_overs: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=20,
        server_default="20",
    )
    total_runs: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    total_wickets: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    legal_balls: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    target_runs: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Globally increasing sequence cursor across all rounds; never reset.
    last_seq: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    striker: Mapped[str] = mapped_column(String(64), nullable=False)
    non_striker: Mapped[str] = mapped_column(String(64), nullable=False)
    current_bowler: Mapped[str] = mapped_column(String(64), nullable=False)
    batting_order_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=2,
        server_default="2",
    )
    bowler_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    rng_seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    def batting_players(self) -> list[str]:
        return list(self.team_a_players if self.batting_team == self.team_a else self.team_b_players)

    def bowling_players(self) -> list[str]:
        return list(self.team_b_players if self.batting_team == self.team_a else self.team_a_players)

    def to_snapshot_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "match_round": self.match_round,
            "innings": self.innings,
            "total_runs": self.total_runs,
            "total_wickets": self.total_wickets,
            "legal_balls": self.legal_balls,
            "target_runs": self.target_runs,
            "last_seq": self.last_seq,
        }
