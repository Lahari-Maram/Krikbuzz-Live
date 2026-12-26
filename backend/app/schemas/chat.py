from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatCreateRequest(BaseModel):
    """Exact chat submission payload."""

    model_config = ConfigDict(extra="ignore")

    text: str = Field(..., max_length=500)

    @field_validator("text")
    @classmethod
    def _validate_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message text cannot be empty or whitespace-only.")
        return cleaned


class ChatMessageResponse(BaseModel):
    id: str
    match_id: str
    user_id: str
    user_name: str
    text: str
    created_at: datetime


class ChatHistoryResponse(BaseModel):
    messages: list[ChatMessageResponse]
