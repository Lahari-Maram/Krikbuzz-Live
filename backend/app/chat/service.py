from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.chat import ChatMessage, RateLimitEvent
from app.models.user import User
from app.schemas.chat import ChatMessageResponse


class RateLimitExceededError(Exception):
    """Raised when a user exceeds the configured sliding-window chat limit."""

    def __init__(self, message: str, retry_after_seconds: int) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _lock_user_row(db: Session, user_id: str) -> None:
    """Serialize rate-limit checks per user across concurrent requests.

    - PostgreSQL: row-level `SELECT ... FOR UPDATE` on `users`.
    - SQLite: no-op `UPDATE` acquiring SQLite's RESERVED write lock before counting.
    """
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect == "postgresql":
        db.execute(select(User.id).where(User.id == user_id).with_for_update()).scalar_one_or_none()
    else:
        db.execute(
            update(User)
            .where(User.id == user_id)
            .values(name=User.name)
        )


def check_and_record_chat_rate_limit(
    db: Session,
    *,
    user_id: str,
    match_id: str,
    max_messages: int = 5,
    window_seconds: int = 10,
    now: datetime | None = None,
) -> None:
    """Enforce `max_messages` per `window_seconds` per user using durable DB state.

    Commits the `RateLimitEvent` immediately so the DB lock is released BEFORE
    any external AI moderation HTTP call runs.
    """
    current = now or datetime.now(timezone.utc)
    window_start = current - timedelta(seconds=window_seconds)

    _lock_user_row(db, user_id)

    recent_count = int(
        db.execute(
            select(func.count(RateLimitEvent.id)).where(
                RateLimitEvent.user_id == user_id,
                RateLimitEvent.scope == "chat",
                RateLimitEvent.created_at >= window_start,
            )
        ).scalar_one()
    )

    if recent_count >= max_messages:
        oldest_in_window = db.execute(
            select(func.min(RateLimitEvent.created_at)).where(
                RateLimitEvent.user_id == user_id,
                RateLimitEvent.scope == "chat",
                RateLimitEvent.created_at >= window_start,
            )
        ).scalar_one_or_none()
        db.rollback()
        if oldest_in_window is not None:
            elapsed = (current - _as_utc(oldest_in_window)).total_seconds()
            retry_after = max(1, int(window_seconds - elapsed) + 1)
        else:
            retry_after = window_seconds
        raise RateLimitExceededError(
            f"Rate limit exceeded: maximum {max_messages} messages per {window_seconds} seconds.",
            retry_after_seconds=retry_after,
        )

    db.add(
        RateLimitEvent(
            user_id=user_id,
            match_id=match_id,
            scope="chat",
            created_at=current,
        )
    )
    db.commit()


def save_approved_chat_message(
    db: Session,
    *,
    match_id: str,
    user: User,
    text: str,
) -> ChatMessageResponse:
    """Persist an approved chat message and return its public response model."""
    msg = ChatMessage(
        match_id=match_id,
        user_id=user.id,
        text=text,
        created_at=datetime.now(timezone.utc),
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return ChatMessageResponse(
        id=msg.id,
        match_id=msg.match_id,
        user_id=msg.user_id,
        user_name=user.name,
        text=msg.text,
        created_at=msg.created_at,
    )


def get_match_chat_history(
    db: Session,
    *,
    match_id: str,
    limit: int = 50,
) -> list[ChatMessageResponse]:
    """Return the most recent approved messages for a match in chronological order."""
    stmt = (
        select(ChatMessage, User.name)
        .join(User, User.id == ChatMessage.user_id)
        .where(ChatMessage.match_id == match_id)
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
        .limit(limit)
    )
    rows = list(db.execute(stmt).all())
    rows.reverse()
    return [
        ChatMessageResponse(
            id=msg.id,
            match_id=msg.match_id,
            user_id=msg.user_id,
            user_name=user_name,
            text=msg.text,
            created_at=msg.created_at,
        )
        for msg, user_name in rows
    ]


def build_chat_ws_event(message: ChatMessageResponse) -> dict[str, Any]:
    """Build the WebSocket event payload for a committed, approved chat message."""
    return {
        "type": "chat",
        "message": message.model_dump(mode="json"),
    }
