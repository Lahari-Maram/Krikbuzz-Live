"""create predictions table

Revision ID: 0003_create_predictions
Revises: 0002_create_matches_balls_leases
Create Date: 2026-12-25 18:06:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_create_predictions"
down_revision: Union[str, None] = "0002_create_matches_balls_leases"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "predictions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("match_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("match_round", sa.Integer(), nullable=False),
        sa.Column("innings", sa.Integer(), nullable=False),
        sa.Column("over_number", sa.Integer(), nullable=False),
        sa.Column("bucket", sa.String(length=8), nullable=False),
        sa.Column("actual_runs", sa.Integer(), nullable=True),
        sa.Column("points", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("innings IN (1, 2)", name="ck_predictions_innings"),
        sa.CheckConstraint("over_number >= 1", name="ck_predictions_over_positive"),
        sa.CheckConstraint("bucket IN ('0-5', '6-10', '11+')", name="ck_predictions_bucket"),
        sa.CheckConstraint(
            "actual_runs IS NULL OR actual_runs >= 0",
            name="ck_predictions_actual_runs",
        ),
        sa.CheckConstraint(
            "points IS NULL OR points IN (0, 3, 10)",
            name="ck_predictions_points",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'settled', 'void')",
            name="ck_predictions_status",
        ),
        sa.ForeignKeyConstraint(["match_id"], ["matches.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "match_id",
            "user_id",
            "match_round",
            "innings",
            "over_number",
            name="uq_predictions_user_over",
        ),
    )
    op.create_index(
        "ix_predictions_settlement_lookup",
        "predictions",
        ["match_id", "match_round", "innings", "over_number", "status"],
        unique=False,
    )
    op.create_index(
        "ix_predictions_leaderboard",
        "predictions",
        ["match_id", "status", "user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_predictions_leaderboard", table_name="predictions")
    op.drop_index("ix_predictions_settlement_lookup", table_name="predictions")
    op.drop_table("predictions")
