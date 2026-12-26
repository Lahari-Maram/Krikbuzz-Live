from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.ai.moderation import (
    ChatModerationProvider,
    ModerationUnavailableError,
    moderate_chat_message,
)
from app.auth.dependencies import get_current_user
from app.chat.service import (
    RateLimitExceededError,
    build_chat_ws_event,
    check_and_record_chat_rate_limit,
    get_match_chat_history,
    save_approved_chat_message,
)
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.matches.service import get_match_by_id
from app.models.user import User
from app.schemas.chat import ChatCreateRequest, ChatHistoryResponse, ChatMessageResponse

router = APIRouter(prefix="/matches", tags=["chat"])


@router.get(
    "/{match_id}/chat",
    response_model=ChatHistoryResponse,
    status_code=status.HTTP_200_OK,
)
def read_match_chat(
    match_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> ChatHistoryResponse:
    """Return approved chat messages scoped to a single match."""
    if get_match_by_id(db, match_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Match '{match_id}' not found.",
        )
    messages = get_match_chat_history(db, match_id=match_id, limit=limit)
    return ChatHistoryResponse(messages=messages)


@router.post(
    "/{match_id}/chat",
    response_model=ChatMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def post_match_chat(
    match_id: str,
    payload: ChatCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ChatMessageResponse:
    """Post an authenticated, rate-limited, safely moderated fan chat message.

    Notice: DB rate-limit lock is acquired and released BEFORE calling the external
    AI moderation API, so slow AI calls never block the simulator or WebSockets.
    """
    if len(payload.text) > settings.chat_max_length:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Message must not exceed {settings.chat_max_length} characters.",
        )

    match_exists = await asyncio.to_thread(get_match_by_id, db, match_id)
    if match_exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Match '{match_id}' not found.",
        )

    try:
        await asyncio.to_thread(
            check_and_record_chat_rate_limit,
            db,
            user_id=current_user.id,
            match_id=match_id,
            max_messages=settings.chat_rate_limit_max_messages,
            window_seconds=settings.chat_rate_limit_window_seconds,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc

    moderation_provider: ChatModerationProvider = request.app.state.moderation_provider
    try:
        decision = await moderate_chat_message(
            payload.text,
            moderation_provider,
            fail_mode=settings.chat_moderation_fail_mode,
        )
    except ModerationUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=decision.reason,
        )

    saved = await asyncio.to_thread(
        save_approved_chat_message,
        db,
        match_id=match_id,
        user=current_user,
        text=payload.text,
    )

    broadcaster = getattr(request.app.state, "broadcaster", None)
    if broadcaster is not None:
        broadcaster.publish(match_id, build_chat_ws_event(saved))

    return saved
