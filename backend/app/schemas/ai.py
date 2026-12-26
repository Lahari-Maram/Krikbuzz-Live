from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BallCommentaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    match_id: str
    ball_id: str
    seq: int
    text: str
    source: Literal["gemini", "fallback", "unavailable"]
    created_at: datetime


class CommentaryListResponse(BaseModel):
    commentary: list[BallCommentaryResponse]


class AskMatchRequest(BaseModel):
    """Exact Ask the Match request contract."""

    model_config = ConfigDict(extra="ignore")

    question: str = Field(..., max_length=400)

    @field_validator("question")
    @classmethod
    def _validate_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be empty or whitespace-only.")
        return cleaned


class AskMatchResponse(BaseModel):
    """Exact Ask the Match response contract."""

    answer: str
