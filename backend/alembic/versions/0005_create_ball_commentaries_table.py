"""create ball_commentaries table

Revision ID: 0005_create_ball_commentaries
Revises: 0004_create_chat_and_rate_limits
Create Date: 2026-12-25 18:13:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_create_ball_commentaries"
down_revision: Union[str, None] = "0004_create_chat_and_rate_limits"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ball_commentaries",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("match_id", sa.String(length=64), nullable=False),
        sa.Column("ball_id", sa.String(length=36), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("seq >= 1", name="ck_ball_commentaries_seq_positive"),
        sa.CheckConstraint(
            "source IN ('gemini', 'fallback', 'unavailable')",
            name="ck_ball_commentaries_source",
        ),
        sa.ForeignKeyConstraint(["ball_id"], ["balls.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["match_id"], ["matches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ball_id", name="uq_ball_commentaries_ball_id"),
        sa.UniqueConstraint("match_id", "seq", name="uq_ball_commentaries_match_seq"),
    )
    op.create_index(
        "ix_ball_commentaries_match_seq",
        "ball_commentaries",
        ["match_id", "seq"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_ball_commentaries_match_seq", table_name="ball_commentaries")
    op.drop_table("ball_commentaries")
