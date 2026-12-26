from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ball import Ball
from app.models.match import Match
from app.schemas.match import (
    BallResponse,
    BatterStats,
    BowlerStats,
    ExtrasBreakdown,
    MatchSummaryResponse,
)
from app.simulator.engine import calculate_run_rate, format_overs


def get_match_by_id(db: Session, match_id: str) -> Match | None:
    return db.get(Match, match_id)


def list_matches(db: Session) -> list[Match]:
    stmt = select(Match).order_by(Match.created_at.asc(), Match.id.asc())
    return list(db.execute(stmt).scalars().all())


def build_match_summary(db: Session, match: Match) -> MatchSummaryResponse:
    """Compute the authoritative scoreboard directly from persisted `balls` rows."""
    stmt = (
        select(Ball)
        .where(
            Ball.match_id == match.id,
            Ball.match_round == match.match_round,
            Ball.innings == match.innings,
        )
        .order_by(Ball.seq.asc())
    )
    innings_balls = list(db.execute(stmt).scalars().all())

    total_runs = 0
    total_wickets = 0
    legal_balls = 0
    wides = 0
    no_balls = 0
    byes = 0
    leg_byes = 0

    batter_totals: dict[str, dict[str, int]] = {}
    bowler_totals: dict[str, dict[str, int]] = {}

    for b in innings_balls:
        total_runs += b.total_runs_on_ball
        if b.is_legal:
            legal_balls += 1
        if b.is_wicket:
            total_wickets += 1

        if b.extras_type == "WD":
            wides += b.extras_runs
        elif b.extras_type == "NB":
            no_balls += b.extras_runs
        elif b.extras_type == "B":
            byes += b.extras_runs
        elif b.extras_type == "LB":
            leg_byes += b.extras_runs

        bat = batter_totals.setdefault(
            b.batter,
            {"runs": 0, "balls": 0, "fours": 0, "sixes": 0},
        )
        bat["runs"] += b.runs_off_bat
        if b.extras_type != "WD":
            bat["balls"] += 1
        if b.runs_off_bat == 4:
            bat["fours"] += 1
        elif b.runs_off_bat == 6:
            bat["sixes"] += 1

        bwl = bowler_totals.setdefault(
            b.bowler,
            {"legal_balls": 0, "runs_conceded": 0, "wickets": 0},
        )
        if b.is_legal:
            bwl["legal_balls"] += 1
        if b.extras_type in ("B", "LB"):
            pass  # Byes and leg-byes are team extras, not charged to the bowler.
        else:
            bwl["runs_conceded"] += b.total_runs_on_ball
        if b.is_wicket and (b.dismissal_type or "").lower() != "run_out":
            bwl["wickets"] += 1

    striker_raw = batter_totals.get(
        match.striker, {"runs": 0, "balls": 0, "fours": 0, "sixes": 0}
    )
    non_striker_raw = batter_totals.get(
        match.non_striker, {"runs": 0, "balls": 0, "fours": 0, "sixes": 0}
    )
    bowler_raw = bowler_totals.get(
        match.current_bowler, {"legal_balls": 0, "runs_conceded": 0, "wickets": 0}
    )

    recent_balls = [BallResponse.model_validate(b) for b in innings_balls[-6:]]

    return MatchSummaryResponse(
        id=match.id,
        title=match.title,
        team_a=match.team_a,
        team_b=match.team_b,
        batting_team=match.batting_team,
        bowling_team=match.bowling_team,
        status=match.status,  # type: ignore[arg-type]
        match_round=match.match_round,
        innings=match.innings,
        max_overs=match.max_overs,
        total_runs=total_runs,
        total_wickets=total_wickets,
        legal_balls=legal_balls,
        overs=format_overs(legal_balls),
        run_rate=calculate_run_rate(total_runs, legal_balls),
        target_runs=match.target_runs,
        last_seq=match.last_seq,
        extras=ExtrasBreakdown(
            wides=wides,
            no_balls=no_balls,
            byes=byes,
            leg_byes=leg_byes,
            total=wides + no_balls + byes + leg_byes,
        ),
        striker=BatterStats(name=match.striker, **striker_raw),
        non_striker=BatterStats(name=match.non_striker, **non_striker_raw),
        current_bowler=BowlerStats(
            name=match.current_bowler,
            overs=format_overs(bowler_raw["legal_balls"]),
            **bowler_raw,
        ),
        recent_balls=recent_balls,
        updated_at=match.updated_at,
    )
