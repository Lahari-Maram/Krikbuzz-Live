from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.commentary.service import get_commentary_since
from app.database.session import get_db
from app.matches.service import get_match_by_id
from app.schemas.ai import BallCommentaryResponse, CommentaryListResponse

router = APIRouter(prefix="/matches", tags=["commentary"])


@router.get(
    "/{match_id}/commentary",
    response_model=CommentaryListResponse,
    status_code=status.HTTP_200_OK,
)
def read_match_commentary(
    match_id: str,
    since: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
) -> CommentaryListResponse:
    """Return persisted ball commentary lines with `seq > since` in ascending order."""
    if get_match_by_id(db, match_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Match '{match_id}' not found.",
        )
    rows = get_commentary_since(db, match_id=match_id, since_seq=since, limit=limit)
    return CommentaryListResponse(
        commentary=[BallCommentaryResponse.model_validate(r) for r in rows]
    )
