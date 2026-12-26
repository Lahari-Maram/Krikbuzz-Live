from __future__ import annotations

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.prediction import Prediction
from app.models.user import User
from app.schemas.prediction import LeaderboardEntry


def get_leaderboard(
    db: Session,
    *,
    match_id: str | None = None,
    limit: int = 100,
) -> list[LeaderboardEntry]:
    """Aggregate settled prediction points per user with deterministic tie handling.

    Only `status = 'settled'` rows contribute points (`pending` and `void` are excluded).
    Ordering:
    1. points DESC
    2. exact_hits DESC
    3. adjacent_hits DESC
    4. lower(user.name) ASC
    5. user.id ASC

    Rank uses standard competition ranking (1, 1, 3) for ties on
    `(points, exact_hits, adjacent_hits)`.
    """
    points_col = func.coalesce(func.sum(Prediction.points), 0).label("points")
    exact_col = func.coalesce(
        func.sum(case((Prediction.points == 10, 1), else_=0)),
        0,
    ).label("exact_hits")
    adjacent_col = func.coalesce(
        func.sum(case((Prediction.points == 3, 1), else_=0)),
        0,
    ).label("adjacent_hits")
    settled_col = func.count(Prediction.id).label("settled_predictions")

    stmt = (
        select(
            User.id,
            User.name,
            points_col,
            exact_col,
            adjacent_col,
            settled_col,
        )
        .join(Prediction, Prediction.user_id == User.id)
        .where(Prediction.status == "settled")
    )
    if match_id is not None:
        stmt = stmt.where(Prediction.match_id == match_id)

    stmt = (
        stmt.group_by(User.id, User.name)
        .order_by(
            points_col.desc(),
            exact_col.desc(),
            adjacent_col.desc(),
            func.lower(User.name).asc(),
            User.id.asc(),
        )
        .limit(limit)
    )

    rows = db.execute(stmt).all()
    entries: list[LeaderboardEntry] = []
    prev_score_key: tuple[int, int, int] | None = None
    current_rank = 0

    for idx, row in enumerate(rows, start=1):
        score_key = (int(row.points), int(row.exact_hits), int(row.adjacent_hits))
        if score_key != prev_score_key:
            current_rank = idx
            prev_score_key = score_key
        entries.append(
            LeaderboardEntry(
                rank=current_rank,
                user_id=row.id,
                name=row.name,
                points=score_key[0],
                exact_hits=score_key[1],
                adjacent_hits=score_key[2],
                settled_predictions=int(row.settled_predictions),
            )
        )

    return entries
