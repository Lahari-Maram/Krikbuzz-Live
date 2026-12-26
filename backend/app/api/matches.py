from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_admin
from app.balls.service import get_balls_since
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.matches.service import build_match_summary, get_match_by_id, list_matches
from app.models.ball import Ball
from app.models.match import Match
from app.models.user import User
from app.schemas.match import (
    BallResponse,
    BallsListResponse,
    MatchesListResponse,
    SimulateResponse,
)
from app.simulator.service import MatchNotFoundError, generate_and_commit_ball
from app.websocket.events import build_ball_event

router = APIRouter(prefix="/matches", tags=["matches"])


@router.get("", response_model=MatchesListResponse, status_code=status.HTTP_200_OK)
def read_matches(db: Session = Depends(get_db)) -> MatchesListResponse:
    """List all matches with scoreboards computed from persisted deliveries."""
    matches = list_matches(db)
    summaries = [build_match_summary(db, match) for match in matches]
    return MatchesListResponse(matches=summaries)


@router.get(
    "/{match_id}/balls",
    response_model=BallsListResponse,
    status_code=status.HTTP_200_OK,
)
def read_match_balls(
    match_id: str,
    since: int = Query(default=0, ge=0, description="Return deliveries with seq > since"),
    limit: int = Query(default=200, ge=1, le=500, description="Maximum deliveries to return"),
    db: Session = Depends(get_db),
) -> BallsListResponse:
    """Return persisted deliveries after `since` in strictly ascending sequence order."""
    match = get_match_by_id(db, match_id)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Match '{match_id}' not found.",
        )

    balls = get_balls_since(db, match_id=match_id, since_seq=since, limit=limit)
    return BallsListResponse(balls=[BallResponse.model_validate(b) for b in balls])


@router.post(
    "/{match_id}/simulate",
    response_model=SimulateResponse,
    status_code=status.HTTP_200_OK,
)
def simulate_next_ball(
    match_id: str,
    request: Request,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SimulateResponse:
    """Admin-only endpoint to manually generate and persist the next delivery."""
    broadcaster = getattr(request.app.state, "broadcaster", None)
    commentary_dispatcher = getattr(request.app.state, "commentary_dispatcher", None)

    def _publish_after_commit(ball: Ball, _match: Match) -> None:
        if broadcaster is not None:
            broadcaster.publish(ball.match_id, build_ball_event(ball))
        if commentary_dispatcher is not None:
            commentary_dispatcher.schedule(ball.match_id, ball.seq)

    try:
        ball, match = generate_and_commit_ball(
            db,
            match_id,
            demo_match_id=settings.demo_match_id,
            on_ball_committed=_publish_after_commit,
        )
    except MatchNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    summary = build_match_summary(db, match)
    return SimulateResponse(ball=BallResponse.model_validate(ball), match=summary)
