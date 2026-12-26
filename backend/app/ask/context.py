from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ball import Ball
from app.models.match import Match
from app.simulator.engine import calculate_run_rate, format_overs


def build_match_context(db: Session, match: Match) -> dict[str, Any]:
    """Assemble a strictly verified match-context snapshot from persisted DB rows."""
    innings_balls = list(
        db.execute(
            select(Ball)
            .where(
                Ball.match_id == match.id,
                Ball.match_round == match.match_round,
                Ball.innings == match.innings,
            )
            .order_by(Ball.seq.asc())
        )
        .scalars()
        .all()
    )

    total_runs = 0
    total_wickets = 0
    legal_balls = 0
    total_fours = 0
    total_sixes = 0
    wides = 0
    no_balls = 0
    byes = 0
    leg_byes = 0

    batter_totals: dict[str, dict[str, Any]] = {}
    bowler_totals: dict[str, dict[str, Any]] = {}
    overs_map: dict[int, list[Ball]] = {}

    for b in innings_balls:
        total_runs += b.total_runs_on_ball
        if b.is_legal:
            legal_balls += 1
        if b.is_wicket:
            total_wickets += 1
        if b.runs_off_bat == 4:
            total_fours += 1
        elif b.runs_off_bat == 6:
            total_sixes += 1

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
            {"name": b.batter, "runs": 0, "balls": 0, "fours": 0, "sixes": 0},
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
            {"name": b.bowler, "legal_balls": 0, "runs_conceded": 0, "wickets": 0},
        )
        if b.is_legal:
            bwl["legal_balls"] += 1
        if b.extras_type not in ("B", "LB"):
            bwl["runs_conceded"] += b.total_runs_on_ball
        if b.is_wicket and (b.dismissal_type or "").lower() != "run_out":
            bwl["wickets"] += 1

        overs_map.setdefault(b.over_number, []).append(b)

    batters_list = sorted(
        batter_totals.values(),
        key=lambda x: (-x["runs"], x["balls"], x["name"]),
    )
    bowlers_list = [
        {**bwl, "overs": format_overs(bwl["legal_balls"])}
        for bwl in sorted(
            bowler_totals.values(),
            key=lambda x: (-x["wickets"], x["runs_conceded"], x["name"]),
        )
    ]

    top_scorer = batters_list[0] if batters_list else None
    top_wicket_taker = (
        bowlers_list[0] if bowlers_list and bowlers_list[0]["wickets"] > 0 else None
    )

    last_over_summary: dict[str, Any] | None = None
    if overs_map:
        latest_over = max(overs_map.keys())
        over_balls = overs_map[latest_over]
        last_over_summary = {
            "over_number": latest_over,
            "total_runs": sum(b.total_runs_on_ball for b in over_balls),
            "wickets": sum(1 for b in over_balls if b.is_wicket),
            "deliveries": [
                {
                    "seq": b.seq,
                    "over_label": f"{b.over_number - 1}.{b.ball_in_over}",
                    "batter": b.batter,
                    "bowler": b.bowler,
                    "runs_off_bat": b.runs_off_bat,
                    "extras_type": b.extras_type,
                    "extras_runs": b.extras_runs,
                    "total_runs_on_ball": b.total_runs_on_ball,
                    "is_wicket": b.is_wicket,
                    "dismissal_type": b.dismissal_type,
                }
                for b in over_balls
            ],
        }

    recent_balls = [
        {
            "seq": b.seq,
            "over_label": f"{b.over_number - 1}.{b.ball_in_over}",
            "batter": b.batter,
            "bowler": b.bowler,
            "runs_off_bat": b.runs_off_bat,
            "extras_type": b.extras_type,
            "extras_runs": b.extras_runs,
            "total_runs_on_ball": b.total_runs_on_ball,
            "is_wicket": b.is_wicket,
            "dismissal_type": b.dismissal_type,
        }
        for b in innings_balls[-6:]
    ]

    return {
        "match_id": match.id,
        "title": match.title,
        "team_a": match.team_a,
        "team_b": match.team_b,
        "batting_team": match.batting_team,
        "bowling_team": match.bowling_team,
        "status": match.status,
        "match_round": match.match_round,
        "innings": match.innings,
        "max_overs": match.max_overs,
        "target_runs": match.target_runs,
        "score": {
            "total_runs": total_runs,
            "total_wickets": total_wickets,
            "legal_balls": legal_balls,
            "overs": format_overs(legal_balls),
            "run_rate": calculate_run_rate(total_runs, legal_balls),
        },
        "extras": {
            "wides": wides,
            "no_balls": no_balls,
            "byes": byes,
            "leg_byes": leg_byes,
            "total": wides + no_balls + byes + leg_byes,
        },
        "boundaries": {
            "total_fours": total_fours,
            "total_sixes": total_sixes,
        },
        "current_batters": {
            "striker": batter_totals.get(
                match.striker,
                {"name": match.striker, "runs": 0, "balls": 0, "fours": 0, "sixes": 0},
            ),
            "non_striker": batter_totals.get(
                match.non_striker,
                {"name": match.non_striker, "runs": 0, "balls": 0, "fours": 0, "sixes": 0},
            ),
        },
        "current_bowler": {
            **bowler_totals.get(
                match.current_bowler,
                {"name": match.current_bowler, "legal_balls": 0, "runs_conceded": 0, "wickets": 0},
            ),
            "overs": format_overs(
                bowler_totals.get(match.current_bowler, {}).get("legal_balls", 0)
            ),
        },
        "top_scorer": top_scorer,
        "top_wicket_taker": top_wicket_taker,
        "batting_scorecard": batters_list,
        "bowling_figures": bowlers_list,
        "last_over": last_over_summary,
        "recent_balls": recent_balls,
    }
