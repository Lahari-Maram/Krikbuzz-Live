from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ball import Ball


def get_balls_since(
    db: Session,
    match_id: str,
    since_seq: int = 0,
    limit: int = 200,
) -> list[Ball]:
    """Return persisted balls for a match with seq > since_seq in ascending order."""
    stmt = (
        select(Ball)
        .where(Ball.match_id == match_id, Ball.seq > since_seq)
        .order_by(Ball.seq.asc())
        .limit(limit)
    )
    return list(db.execute(stmt).scalars().all())
