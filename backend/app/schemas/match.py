from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class BallResponse(BaseModel):
    """Public representation of a persisted delivery."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    match_id: str
    seq: int
    match_round: int
    innings: int
    over_number: int
    ball_in_over: int
    is_legal: bool
    batter: str
    bowler: str
    runs_off_bat: int
    extras_type: Literal["WD", "NB", "B", "LB"] | None
    extras_runs: int
    total_runs_on_ball: int
    is_wicket: bool
    dismissal_type: str | None
    dismissed_batter: str | None
    created_at: datetime


class BallsListResponse(BaseModel):
    """Exact contract for GET /api/matches/{id}/balls?since={seq}."""

    balls: list[BallResponse]


class ExtrasBreakdown(BaseModel):
    wides: int
    no_balls: int
    byes: int
    leg_byes: int
    total: int


class BatterStats(BaseModel):
    name: str
    runs: int
    balls: int
    fours: int
    sixes: int


class BowlerStats(BaseModel):
    name: str
    overs: str
    legal_balls: int
    runs_conceded: int
    wickets: int


class MatchSummaryResponse(BaseModel):
    """Match metadata paired with scoreboard derived from persisted deliveries."""

    id: str
    title: str
    team_a: str
    team_b: str
    batting_team: str
    bowling_team: str
    status: Literal["live", "paused", "completed"]
    match_round: int
    innings: int
    max_overs: int
    total_runs: int
    total_wickets: int
    legal_balls: int
    overs: str
    run_rate: float
    target_runs: int | None
    last_seq: int
    extras: ExtrasBreakdown
    striker: BatterStats
    non_striker: BatterStats
    current_bowler: BowlerStats
    recent_balls: list[BallResponse]
    updated_at: datetime


class MatchesListResponse(BaseModel):
    matches: list[MatchSummaryResponse]


class SimulateResponse(BaseModel):
    ball: BallResponse
    match: MatchSummaryResponse
