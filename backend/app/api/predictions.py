from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database.session import get_db
from app.leaderboard.service import get_leaderboard
from app.matches.service import get_match_by_id
from app.models.user import User
from app.predictions.service import (
    DuplicatePredictionError,
    InvalidPredictionError,
    PredictionLockedError,
    PredictionMatchNotFoundError,
    create_prediction,
)
from app.schemas.prediction import (
    LeaderboardResponse,
    PredictionCreateRequest,
    PredictionResponse,
)

router = APIRouter(tags=["predictions"])


@router.post(
    "/matches/{match_id}/predictions",
    response_model=PredictionResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_prediction(
    match_id: str,
    payload: PredictionCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PredictionResponse:
    """Submit a run-bucket prediction for an upcoming over (authenticated users only)."""
    try:
        prediction = create_prediction(
            db,
            match_id=match_id,
            user_id=current_user.id,
            innings=payload.innings,
            over_number=payload.over,
            bucket=payload.bucket,
        )
    except PredictionMatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvalidPredictionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (PredictionLockedError, DuplicatePredictionError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return PredictionResponse.model_validate(prediction)


@router.get(
    "/matches/{match_id}/leaderboard",
    response_model=LeaderboardResponse,
    status_code=status.HTTP_200_OK,
)
def read_match_leaderboard(
    match_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> LeaderboardResponse:
    """Return ranked prediction leaderboard for a specific match."""
    if get_match_by_id(db, match_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Match '{match_id}' not found.",
        )
    entries = get_leaderboard(db, match_id=match_id, limit=limit)
    return LeaderboardResponse(match_id=match_id, leaderboard=entries)


@router.get(
    "/leaderboard",
    response_model=LeaderboardResponse,
    status_code=status.HTTP_200_OK,
)
def read_global_leaderboard(
    matchId: str | None = Query(default=None, alias="matchId"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> LeaderboardResponse:
    """Return global prediction leaderboard (optionally filtered by matchId)."""
    if matchId is not None and get_match_by_id(db, matchId) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Match '{matchId}' not found.",
        )
    entries = get_leaderboard(db, match_id=matchId, limit=limit)
    return LeaderboardResponse(match_id=matchId, leaderboard=entries)
