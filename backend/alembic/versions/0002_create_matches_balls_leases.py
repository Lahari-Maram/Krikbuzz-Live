"""create matches, balls, and simulator_leases tables

Revision ID: 0002_create_matches_balls_leases
Revises: 0001_create_users
Create Date: 2026-12-25 17:58:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_create_matches_balls_leases"
down_revision: Union[str, None] = "0001_create_users"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "matches",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("team_a", sa.String(length=64), nullable=False),
        sa.Column("team_b", sa.String(length=64), nullable=False),
        sa.Column("batting_team", sa.String(length=64), nullable=False),
        sa.Column("bowling_team", sa.String(length=64), nullable=False),
        sa.Column("team_a_players", sa.JSON(), nullable=False),
        sa.Column("team_b_players", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="live", nullable=False),
        sa.Column("match_round", sa.Integer(), server_default="1", nullable=False),
        sa.Column("innings", sa.Integer(), server_default="1", nullable=False),
        sa.Column("max_overs", sa.Integer(), server_default="20", nullable=False),
        sa.Column("total_runs", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_wickets", sa.Integer(), server_default="0", nullable=False),
        sa.Column("legal_balls", sa.Integer(), server_default="0", nullable=False),
        sa.Column("target_runs", sa.Integer(), nullable=True),
        sa.Column("last_seq", sa.Integer(), server_default="0", nullable=False),
        sa.Column("striker", sa.String(length=64), nullable=False),
        sa.Column("non_striker", sa.String(length=64), nullable=False),
        sa.Column("current_bowler", sa.String(length=64), nullable=False),
        sa.Column("batting_order_index", sa.Integer(), server_default="2", nullable=False),
        sa.Column("bowler_index", sa.Integer(), server_default="0", nullable=False),
        sa.Column("rng_seed", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('live', 'paused', 'completed')",
            name="ck_matches_status",
        ),
        sa.CheckConstraint("innings IN (1, 2)", name="ck_matches_innings"),
        sa.CheckConstraint("max_overs >= 1", name="ck_matches_max_overs"),
        sa.CheckConstraint("last_seq >= 0", name="ck_matches_last_seq"),
        sa.CheckConstraint("total_runs >= 0", name="ck_matches_total_runs"),
        sa.CheckConstraint(
            "total_wickets >= 0 AND total_wickets <= 10",
            name="ck_matches_total_wickets",
        ),
        sa.CheckConstraint("legal_balls >= 0", name="ck_matches_legal_balls"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "balls",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("match_id", sa.String(length=64), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("match_round", sa.Integer(), nullable=False),
        sa.Column("innings", sa.Integer(), nullable=False),
        sa.Column("over_number", sa.Integer(), nullable=False),
        sa.Column("ball_in_over", sa.Integer(), nullable=False),
        sa.Column("is_legal", sa.Boolean(), nullable=False),
        sa.Column("batter", sa.String(length=64), nullable=False),
        sa.Column("bowler", sa.String(length=64), nullable=False),
        sa.Column("runs_off_bat", sa.Integer(), nullable=False),
        sa.Column("extras_type", sa.String(length=4), nullable=True),
        sa.Column("extras_runs", sa.Integer(), nullable=False),
        sa.Column("total_runs_on_ball", sa.Integer(), nullable=False),
        sa.Column("is_wicket", sa.Boolean(), nullable=False),
        sa.Column("dismissal_type", sa.String(length=32), nullable=True),
        sa.Column("dismissed_batter", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("seq >= 1", name="ck_balls_seq_positive"),
        sa.CheckConstraint("innings IN (1, 2)", name="ck_balls_innings"),
        sa.CheckConstraint("over_number >= 1", name="ck_balls_over_positive"),
        sa.CheckConstraint(
            "ball_in_over >= 1 AND ball_in_over <= 6",
            name="ck_balls_ball_in_over",
        ),
        sa.CheckConstraint("runs_off_bat >= 0", name="ck_balls_runs_off_bat"),
        sa.CheckConstraint("extras_runs >= 0", name="ck_balls_extras_runs"),
        sa.CheckConstraint("total_runs_on_ball >= 0", name="ck_balls_total_runs"),
        sa.CheckConstraint(
            "extras_type IS NULL OR extras_type IN ('WD', 'NB', 'B', 'LB')",
            name="ck_balls_extras_type",
        ),
        sa.ForeignKeyConstraint(["match_id"], ["matches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("match_id", "seq", name="uq_balls_match_seq"),
    )
    op.create_index(
        "ix_balls_match_round_innings_over",
        "balls",
        ["match_id", "match_round", "innings", "over_number"],
        unique=False,
    )

    op.create_table(
        "simulator_leases",
        sa.Column("match_id", sa.String(length=64), nullable=False),
        sa.Column("owner_id", sa.String(length=64), nullable=False),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["match_id"], ["matches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("match_id"),
    )


def downgrade() -> None:
    op.drop_table("simulator_leases")
    op.drop_index("ix_balls_match_round_innings_over", table_name="balls")
    op.drop_table("balls")
    op.drop_table("matches")
