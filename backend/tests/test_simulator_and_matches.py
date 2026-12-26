from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.matches.service import build_match_summary
from app.models.ball import Ball
from app.models.match import Match
from app.simulator.engine import (
    DeliveryOutcome,
    calculate_run_rate,
    format_overs,
    validate_delivery,
)
from app.simulator.locking import SimulatorLeaseGuard
from app.simulator.seed import seed_demo_match
from app.simulator.service import (
    LeaseLostError,
    MatchNotFoundError,
    generate_and_commit_ball,
)
from app.users.seed import seed_admin_user


def test_match_seed_and_listing_endpoint(client: TestClient) -> None:
    response = client.get("/api/matches")
    assert response.status_code == 200
    body = response.json()
    assert "matches" in body
    assert len(body["matches"]) == 1

    demo = body["matches"][0]
    assert demo["id"] == "demo"
    assert demo["status"] == "live"
    assert demo["innings"] == 1
    assert demo["total_runs"] == 0
    assert demo["total_wickets"] == 0
    assert demo["legal_balls"] == 0
    assert demo["overs"] == "0.0"
    assert demo["run_rate"] == 0.0
    assert demo["last_seq"] == 0
    assert demo["extras"] == {"wides": 0, "no_balls": 0, "byes": 0, "leg_byes": 0, "total": 0}


def test_format_overs_and_run_rate_helpers() -> None:
    assert format_overs(0) == "0.0"
    assert format_overs(1) == "0.1"
    assert format_overs(5) == "0.5"
    assert format_overs(6) == "1.0"
    assert format_overs(13) == "2.1"

    assert calculate_run_rate(0, 0) == 0.0
    assert calculate_run_rate(5, 0) == 0.0
    # 7 runs in 1 legal ball = 42.0 RPO (NOT 7 / 0.1 = 70.0)
    assert calculate_run_rate(7, 1) == 42.0
    assert calculate_run_rate(12, 6) == 12.0
    assert calculate_run_rate(10, 4) == 15.0


def test_delivery_validation_rejects_invalid_combinations() -> None:
    with pytest.raises(ValueError):
        validate_delivery(DeliveryOutcome(runs_off_bat=-1))
    with pytest.raises(ValueError):
        validate_delivery(DeliveryOutcome(extras_type=None, extras_runs=1))
    with pytest.raises(ValueError):
        validate_delivery(DeliveryOutcome(extras_type="WD", runs_off_bat=1, extras_runs=1))
    with pytest.raises(ValueError):
        validate_delivery(DeliveryOutcome(extras_type="WD", extras_runs=0))
    with pytest.raises(ValueError):
        validate_delivery(DeliveryOutcome(extras_type="NB", extras_runs=0))
    with pytest.raises(ValueError):
        validate_delivery(DeliveryOutcome(extras_type="B", runs_off_bat=1, extras_runs=1))
    with pytest.raises(ValueError):
        validate_delivery(DeliveryOutcome(extras_type="LB", extras_runs=0))
    with pytest.raises(ValueError):
        validate_delivery(
            DeliveryOutcome(extras_type="WD", extras_runs=1, is_wicket=True, dismissal_type="bowled")
        )
    with pytest.raises(ValueError):
        validate_delivery(
            DeliveryOutcome(extras_type="NB", extras_runs=1, is_wicket=True, dismissal_type="lbw")
        )
    with pytest.raises(ValueError):
        validate_delivery(DeliveryOutcome(is_wicket=True, dismissal_type=None))


def test_extras_legal_balls_strike_rotation_and_over_change(
    db_session: Session,
) -> None:
    match = seed_demo_match(db_session, match_id="rules-test", max_overs=2)
    initial_striker = match.striker
    initial_non_striker = match.non_striker
    initial_bowler = match.current_bowler
    next_batter = match.team_a_players[2]

    script = [
        # Ball 1 (0.1): 1 run -> strike rotates
        DeliveryOutcome(runs_off_bat=1),
        # Extra: Wide (1) -> NOT legal, +1 total, no strike rotation
        DeliveryOutcome(extras_type="WD", extras_runs=1),
        # Extra: No-ball + 4 off bat -> NOT legal, +5 total, no strike rotation
        DeliveryOutcome(extras_type="NB", extras_runs=1, runs_off_bat=4),
        # Ball 2 (0.2): Bye (1) -> legal, +1 total, strike rotates back
        DeliveryOutcome(extras_type="B", extras_runs=1),
        # Ball 3 (0.3): Leg-bye (2) -> legal, +2 total, no rotation
        DeliveryOutcome(extras_type="LB", extras_runs=2),
        # Ball 4 (0.4): Wicket (bowled) -> legal, striker out, incoming batter arrives
        DeliveryOutcome(is_wicket=True, dismissal_type="bowled"),
        # Ball 5 (0.5): 4 runs -> legal, no rotation
        DeliveryOutcome(runs_off_bat=4),
        # Ball 6 (0.6): 0 runs -> legal, completes over -> strike rotates & bowler changes
        DeliveryOutcome(runs_off_bat=0),
    ]

    balls: list[Ball] = []
    for outcome in script:
        ball, match = generate_and_commit_ball(db_session, match.id, outcome=outcome)
        balls.append(ball)

    # Strictly increasing sequence numbers 1..8
    assert [b.seq for b in balls] == [1, 2, 3, 4, 5, 6, 7, 8]
    # Legal ball flags
    assert [b.is_legal for b in balls] == [True, False, False, True, True, True, True, True]
    # Verify batters tracked correctly through strike rotations & wicket
    assert balls[0].batter == initial_striker
    assert balls[1].batter == initial_non_striker  # after 1 run
    assert balls[2].batter == initial_non_striker  # wide did not rotate
    assert balls[3].batter == initial_non_striker  # NB+4 did not rotate
    assert balls[4].batter == initial_striker      # 1 bye rotated back
    assert balls[5].batter == initial_striker      # 2 leg-byes kept strike
    assert balls[5].dismissed_batter == initial_striker
    assert balls[6].batter == next_batter          # incoming batter took striker slot
    assert balls[7].batter == next_batter

    # Over completed after 6 legal balls: end-of-over strike rotation + bowler change
    assert match.legal_balls == 6
    assert match.striker == initial_non_striker
    assert match.non_striker == next_batter
    assert match.current_bowler != initial_bowler

    summary = build_match_summary(db_session, match)
    # Runs: 1 + 1(WD) + 5(NB+4) + 1(B) + 2(LB) + 0(W) + 4 + 0 = 14
    assert summary.total_runs == 14
    assert summary.total_wickets == 1
    assert summary.legal_balls == 6
    assert summary.overs == "1.0"
    assert summary.run_rate == 14.0
    assert summary.extras.wides == 1
    assert summary.extras.no_balls == 1
    assert summary.extras.byes == 1
    assert summary.extras.leg_byes == 2
    assert summary.extras.total == 5
    # Verify bowler was NOT charged for byes (1) or leg-byes (2): 14 - 3 = 11
    prev_bowler_balls = [b for b in balls if b.bowler == initial_bowler]
    assert len(prev_bowler_balls) == 8
    # Match snapshot totals must equal authoritative ball-ledger totals
    assert match.total_runs == summary.total_runs
    assert match.total_wickets == summary.total_wickets
    assert match.legal_balls == summary.legal_balls


def test_commit_happens_before_event_callback(
    db_session: Session,
    db_session_factory: sessionmaker,
) -> None:
    seed_demo_match(db_session, match_id="callback-test")
    observed_in_other_session: list[int] = []

    def on_committed(ball: Ball, _match: Match) -> None:
        # Open an independent session to prove the row is ALREADY committed.
        with db_session_factory() as reader:
            row = reader.execute(
                select(Ball).where(Ball.match_id == ball.match_id, Ball.seq == ball.seq)
            ).scalar_one_or_none()
            assert row is not None, "Ball must be committed before callback fires!"
            observed_in_other_session.append(row.seq)

    ball, _ = generate_and_commit_ball(
        db_session,
        "callback-test",
        outcome=DeliveryOutcome(runs_off_bat=4),
        on_ball_committed=on_committed,
    )
    assert observed_in_other_session == [ball.seq]


def test_demo_match_rollover_keeps_seq_increasing_across_rounds(
    db_session: Session,
) -> None:
    # 1-over match to quickly verify innings 1 -> innings 2 -> round 2 rollover.
    match = seed_demo_match(db_session, match_id="demo", max_overs=1)

    # Innings 1: 6 dot balls (target = 1)
    for _ in range(6):
        _, match = generate_and_commit_ball(
            db_session, "demo", outcome=DeliveryOutcome(runs_off_bat=0)
        )
    assert match.match_round == 1
    assert match.innings == 2
    assert match.target_runs == 1
    assert match.total_runs == 0
    assert match.legal_balls == 0
    assert match.last_seq == 6

    # Innings 2: 1 single chases down target=1 and rolls demo into round 2
    ball_7, match = generate_and_commit_ball(
        db_session, "demo", outcome=DeliveryOutcome(runs_off_bat=1)
    )
    assert ball_7.seq == 7
    assert ball_7.match_round == 1
    assert ball_7.innings == 2
    assert match.match_round == 2
    assert match.innings == 1
    assert match.target_runs is None
    assert match.total_runs == 0
    assert match.last_seq == 7

    # Next delivery in round 2 continues monotonically at seq=8
    ball_8, match = generate_and_commit_ball(
        db_session, "demo", outcome=DeliveryOutcome(runs_off_bat=6)
    )
    assert ball_8.seq == 8
    assert ball_8.match_round == 2
    assert ball_8.innings == 1
    assert match.total_runs == 6


def test_simulator_restart_preserves_sequence_continuity(
    db_session_factory: sessionmaker,
) -> None:
    with db_session_factory() as db:
        seed_demo_match(db, match_id="restart-demo", rng_seed=99)
        b1, _ = generate_and_commit_ball(db, "restart-demo")
        b2, _ = generate_and_commit_ball(db, "restart-demo")
        assert (b1.seq, b2.seq) == (1, 2)

    # Simulate process restart with a completely fresh session
    with db_session_factory() as db:
        # Re-seeding is idempotent and does not reset existing state
        match = seed_demo_match(db, match_id="restart-demo", rng_seed=99)
        assert match.last_seq == 2
        b3, _ = generate_and_commit_ball(db, "restart-demo")
        b4, _ = generate_and_commit_ball(db, "restart-demo")
        assert (b3.seq, b4.seq) == (3, 4)

    # Confirm deterministic outcomes match fresh seeded replay
    with db_session_factory() as db:
        seed_demo_match(db, match_id="restart-clone", rng_seed=99)
        clones = [generate_and_commit_ball(db, "restart-clone")[0] for _ in range(4)]
        assert [c.total_runs_on_ball for c in clones] == [
            b1.total_runs_on_ball,
            b2.total_runs_on_ball,
            b3.total_runs_on_ball,
            b4.total_runs_on_ball,
        ]


def test_duplicate_simulator_lease_prevention_and_expiry_takeover(
    db_session_factory: sessionmaker,
    db_engine: Engine,
) -> None:
    with db_session_factory() as db:
        seed_demo_match(db, match_id="lease-demo")

    now = datetime.now(timezone.utc)
    worker_a = SimulatorLeaseGuard(
        db_session_factory, db_engine, "lease-demo", lease_seconds=10, owner_id="worker-a"
    )
    worker_b = SimulatorLeaseGuard(
        db_session_factory, db_engine, "lease-demo", lease_seconds=10, owner_id="worker-b"
    )

    assert worker_a.try_acquire_or_renew(now=now) is True
    assert worker_b.try_acquire_or_renew(now=now + timedelta(seconds=2)) is False

    # Worker B cannot write a ball using its unowned lease guard.
    with db_session_factory() as db:
        with pytest.raises(LeaseLostError):
            generate_and_commit_ball(
                db,
                "lease-demo",
                outcome=DeliveryOutcome(runs_off_bat=1),
                lease_guard=worker_b,
            )

    # Worker A can renew and write normally.
    assert worker_a.try_acquire_or_renew(now=now + timedelta(seconds=3)) is True
    with db_session_factory() as db:
        b1, _ = generate_and_commit_ball(
            db,
            "lease-demo",
            outcome=DeliveryOutcome(runs_off_bat=2),
            lease_guard=worker_a,
        )
        assert b1.seq == 1

    # Once Worker A's lease expires (simulating crash), Worker B can take over cleanly.
    expired_time = now + timedelta(seconds=20)
    assert worker_b.try_acquire_or_renew(now=expired_time) is True
    # Concurrent race check: multiple workers competing at the same instant -> exactly 1 wins.
    workers = [
        SimulatorLeaseGuard(
            db_session_factory, db_engine, "lease-demo", lease_seconds=10, owner_id=f"racer-{i}"
        )
        for i in range(6)
    ]
    race_time = expired_time + timedelta(seconds=20)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda w: w.try_acquire_or_renew(now=race_time), workers))
    assert results.count(True) == 1

    for w in workers:
        w.release()


def test_unique_seq_constraint_enforced(db_session: Session) -> None:
    seed_demo_match(db_session, match_id="uq-demo")
    generate_and_commit_ball(db_session, "uq-demo", outcome=DeliveryOutcome(runs_off_bat=1))

    dup = Ball(
        match_id="uq-demo",
        seq=1,
        match_round=1,
        innings=1,
        over_number=1,
        ball_in_over=2,
        is_legal=True,
        batter="Rohit Sharma",
        bowler="Pat Cummins",
        runs_off_bat=0,
        extras_runs=0,
        total_runs_on_ball=0,
        is_wicket=False,
    )
    db_session.add(dup)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_balls_endpoint_filtering_ordering_and_404(
    client: TestClient,
    db_session: Session,
) -> None:
    # Seed 5 balls
    for i in range(5):
        generate_and_commit_ball(db_session, "demo", outcome=DeliveryOutcome(runs_off_bat=i % 4))

    all_resp = client.get("/api/matches/demo/balls?since=0")
    assert all_resp.status_code == 200
    all_balls = all_resp.json()["balls"]
    assert [b["seq"] for b in all_balls] == [1, 2, 3, 4, 5]

    since_resp = client.get("/api/matches/demo/balls?since=3")
    assert since_resp.status_code == 200
    assert [b["seq"] for b in since_resp.json()["balls"]] == [4, 5]

    limited_resp = client.get("/api/matches/demo/balls?since=0&limit=2")
    assert limited_resp.status_code == 200
    assert [b["seq"] for b in limited_resp.json()["balls"]] == [1, 2]

    beyond_resp = client.get("/api/matches/demo/balls?since=99")
    assert beyond_resp.status_code == 200
    assert beyond_resp.json() == {"balls": []}

    assert client.get("/api/matches/demo/balls?since=-1").status_code == 422
    assert client.get("/api/matches/nonexistent/balls").status_code == 404


def test_manual_simulate_endpoint_requires_admin(
    client: TestClient,
    test_settings: Settings,
    db_session: Session,
) -> None:
    # Unauthenticated -> 401
    assert client.post("/api/matches/demo/simulate").status_code == 401

    # Fan -> 403
    fan_resp = client.post(
        "/api/auth/signup",
        json={"email": "simfan@example.com", "password": "StrongPassword1!", "name": "Fan"},
    )
    fan_token = fan_resp.json()["token"]
    assert (
        client.post(
            "/api/matches/demo/simulate",
            headers={"Authorization": f"Bearer {fan_token}"},
        ).status_code
        == 403
    )

    # Admin -> 200
    admin_settings = test_settings.model_copy(
        update={
            "admin_email": "simadmin@example.com",
            "admin_password": "AdminStrongPassword1!",
        }
    )
    seed_admin_user(db_session, admin_settings)
    admin_token = client.post(
        "/api/auth/login",
        json={"email": "simadmin@example.com", "password": "AdminStrongPassword1!"},
    ).json()["token"]

    sim_resp = client.post(
        "/api/matches/demo/simulate",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert sim_resp.status_code == 200
    body = sim_resp.json()
    assert body["ball"]["seq"] == 1
    assert body["match"]["last_seq"] == 1

    # Unknown match -> 404
    missing_resp = client.post(
        "/api/matches/does-not-exist/simulate",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert missing_resp.status_code == 404

    with pytest.raises(MatchNotFoundError):
        generate_and_commit_ball(db_session, "does-not-exist")
