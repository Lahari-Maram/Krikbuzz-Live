from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.ai.ask import (
    AskMatchProvider,
    AskMatchUnavailableError,
    check_question_guardrails,
)
from app.ask.context import build_match_context
from app.auth.dependencies import get_current_user
from app.database.session import get_db
from app.matches.service import get_match_by_id
from app.models.user import User
from app.schemas.ai import AskMatchRequest, AskMatchResponse

router = APIRouter(prefix="/matches", tags=["ask"])


@router.post(
    "/{match_id}/ask",
    response_model=AskMatchResponse,
    status_code=status.HTTP_200_OK,
)
async def ask_the_match(
    match_id: str,
    payload: AskMatchRequest,
    request: Request,
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AskMatchResponse:
    """Answer match questions strictly from persisted DB match data (auth required)."""
    match = await asyncio.to_thread(get_match_by_id, db, match_id)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Match '{match_id}' not found.",
        )

    # Reject prompt injections and clearly out-of-scope questions before calling Gemini.
    guardrail_refusal = check_question_guardrails(payload.question)
    if guardrail_refusal is not None:
        return AskMatchResponse(answer=guardrail_refusal)

    context = await asyncio.to_thread(build_match_context, db, match)
    provider: AskMatchProvider = request.app.state.ask_provider

    try:
        answer = await provider.answer_question(payload.question, context)
    except AskMatchUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    return AskMatchResponse(answer=answer)
