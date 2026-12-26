from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.models.match import Match

logger = logging.getLogger(__name__)

DEMO_TEAM_A = "India XI"
DEMO_TEAM_B = "Australia XI"

DEMO_TEAM_A_PLAYERS = [
    "Rohit Sharma",
    "Shubman Gill",
    "Virat Kohli",
    "Suryakumar Yadav",
    "KL Rahul",
    "Hardik Pandya",
    "Ravindra Jadeja",
    "Axar Patel",
    "Kuldeep Yadav",
    "Jasprit Bumrah",
    "Mohammed Siraj",
]

DEMO_TEAM_B_PLAYERS = [
    "Travis Head",
    "Mitchell Marsh",
    "Steven Smith",
    "Glenn Maxwell",
    "Marcus Stoinis",
    "Josh Inglis",
    "Pat Cummins",
    "Mitchell Starc",
    "Adam Zampa",
    "Josh Hazlewood",
    "Nathan Ellis",
]


def seed_demo_match(
    db: Session,
    *,
    match_id: str = "demo",
    max_overs: int = 20,
    rng_seed: int = 20260101,
) -> Match:
    """Create the always-live demo match idempotently if it does not already exist."""
    existing = db.get(Match, match_id)
    if existing is not None:
        return existing

    demo = Match(
        id=match_id,
        title=f"{DEMO_TEAM_A} vs {DEMO_TEAM_B} — Live Demo",
        team_a=DEMO_TEAM_A,
        team_b=DEMO_TEAM_B,
        batting_team=DEMO_TEAM_A,
        bowling_team=DEMO_TEAM_B,
        team_a_players=list(DEMO_TEAM_A_PLAYERS),
        team_b_players=list(DEMO_TEAM_B_PLAYERS),
        status="live",
        match_round=1,
        innings=1,
        max_overs=max_overs,
        total_runs=0,
        total_wickets=0,
        legal_balls=0,
        target_runs=None,
        last_seq=0,
        striker=DEMO_TEAM_A_PLAYERS[0],
        non_striker=DEMO_TEAM_A_PLAYERS[1],
        current_bowler=DEMO_TEAM_B_PLAYERS[-5],
        batting_order_index=2,
        bowler_index=0,
        rng_seed=rng_seed,
    )
    db.add(demo)
    db.commit()
    db.refresh(demo)
    logger.info("Seeded live demo match '%s'.", match_id)
    return demo
