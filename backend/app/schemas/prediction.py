from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

BucketType = Literal["0-5", "6-10", "11+"]


class PredictionCreateRequest(BaseModel):
    """Exact prediction submission payload."""

    model_config = ConfigDict(extra="ignore")

    innings: Literal[1, 2]
    over: int = Field(..., ge=1)
    bucket: BucketType


class PredictionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: str
    match_id: str
    user_id: str
    match_round: int
    innings: int
    over: int = Field(validation_alias="over_number")
    bucket: BucketType
    actual_runs: int | None
    points: int | None
    status: Literal["pending", "settled", "void"]
    created_at: datetime
    settled_at: datetime | None


class LeaderboardEntry(BaseModel):
    rank: int
    user_id: str
    name: str
    points: int
    exact_hits: int
    adjacent_hits: int
    settled_predictions: int


class LeaderboardResponse(BaseModel):
    match_id: str | None = None
    leaderboard: list[LeaderboardEntry]
