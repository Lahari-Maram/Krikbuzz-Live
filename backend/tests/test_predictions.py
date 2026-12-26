from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models.prediction import Prediction
from app.predictions.scoring import bucket_for_runs, score_prediction
from app.predictions.service import DuplicatePredictionError, create_prediction
from app.simulator.engine import DeliveryOutcome
from app.simulator.seed import seed_demo_match
from app.simulator.service import generate_and_commit_ball


def _signup(client: TestClient, email: str, name: str) -> tuple[str, str]:
    resp = client.post(
        "/api/auth/signup",
        json={"email": email, "password": "StrongPassword123!", "name": name},
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["token"], data["user"]["id"]


def test_scoring_boundaries_and_adjacency() -> None:
    assert bucket_for_runs(0) == "0-5"
    assert bucket_for_runs(5) == "0-5"
    assert bucket_for_runs(6) == "6-10"
    assert bucket_for_runs(10) == "6-10"
    assert bucket_for_runs(11) == "11+"
    assert bucket_for_runs(25) == "11+"

    # Exact = 10
    assert score_prediction("0-5", 3) == 10
    assert score_prediction("6-10", 8) == 10
    assert score_prediction("11+", 14) == 10

    # Adjacent = 3
    assert score_prediction("0-5", 6) == 3
    assert score_prediction("6-10", 5) == 3
    assert score_prediction("6-10", 11) == 3
    assert score_prediction("11+", 10) == 3

    # Non-adjacent = 0
    assert score_prediction("0-5", 11) == 0
    assert score_prediction("11+", 0) == 0


def test_prediction_auth_validation_and_duplicate_constraint(
    client: TestClient,
    db_session: Session,
) -> None:
    # Unauthenticated -> 401
    assert (
        client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": 1, "bucket": "0-5"},
        ).status_code
        == 401
    )

    token, user_id = _signup(client, "predfan@example.com", "Predictor")
    headers = {"Authorization": f"Bearer {token}"}

    # Invalid payloads -> 422
    assert (
        client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": 1, "bucket": "1-5"},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/matches/demo/predictions",
            json={"innings": 3, "over": 1, "bucket": "0-5"},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": 0, "bucket": "0-5"},
            headers=headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": 21, "bucket": "0-5"},
            headers=headers,
        ).status_code
        == 422
    )

    # Unknown match -> 404
    assert (
        client.post(
            "/api/matches/no-such-match/predictions",
            json={"innings": 1, "over": 1, "bucket": "0-5"},
            headers=headers,
        ).status_code
        == 404
    )

    # Valid submission -> 201
    ok = client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 1, "bucket": "6-10"},
        headers=headers,
    )
    assert ok.status_code == 201
    body = ok.json()
    assert body["match_id"] == "demo"
    assert body["user_id"] == user_id
    assert body["innings"] == 1
    assert body["over"] == 1
    assert body["bucket"] == "6-10"
    assert body["status"] == "pending"
    assert body["points"] is None

    # Duplicate via API -> 409
    dup = client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 1, "bucket": "11+"},
        headers=headers,
    )
    assert dup.status_code == 409

    # Direct DB unique constraint check
    db_dup = Prediction(
        match_id="demo",
        user_id=user_id,
        match_round=1,
        innings=1,
        over_number=1,
        bucket="0-5",
        status="pending",
    )
    db_session.add(db_dup)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


@pytest.mark.parametrize(
    "first_delivery",
    [
        DeliveryOutcome(runs_off_bat=0),
        DeliveryOutcome(extras_type="WD", extras_runs=1),
        DeliveryOutcome(extras_type="NB", extras_runs=1, runs_off_bat=0),
    ],
)
def test_prediction_locks_on_first_delivery_including_wides_and_noballs(
    client: TestClient,
    db_session: Session,
    first_delivery: DeliveryOutcome,
) -> None:
    token, _ = _signup(client, "lockfan@example.com", "Lock Fan")
    headers = {"Authorization": f"Bearer {token}"}

    generate_and_commit_ball(db_session, "demo", outcome=first_delivery)

    # Over 1 is now locked immediately (even after WD or NB)
    locked = client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 1, "bucket": "0-5"},
        headers=headers,
    )
    assert locked.status_code == 409

    # Over 2 has not started yet -> still open!
    open_resp = client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 2, "bucket": "6-10"},
        headers=headers,
    )
    assert open_resp.status_code == 201


def test_settlement_waits_for_over_end_and_includes_all_extras(
    client: TestClient,
    db_session: Session,
) -> None:
    tok_exact, uid_exact = _signup(client, "exact@example.com", "Alice")
    tok_adj, uid_adj = _signup(client, "adj@example.com", "Bob")
    tok_wrong, uid_wrong = _signup(client, "wrong@example.com", "Cara")

    # Actual over total will be: 2 + 1(WD) + 5(NB+4) + 1(B) + 2(LB) + 0 + 0 + 0 = 11 ("11+")
    assert client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 1, "bucket": "11+"},
        headers={"Authorization": f"Bearer {tok_exact}"},
    ).status_code == 201
    assert client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 1, "bucket": "6-10"},
        headers={"Authorization": f"Bearer {tok_adj}"},
    ).status_code == 201
    assert client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 1, "bucket": "0-5"},
        headers={"Authorization": f"Bearer {tok_wrong}"},
    ).status_code == 201

    first_seven = [
        DeliveryOutcome(runs_off_bat=2),                      # legal 1 (total 2)
        DeliveryOutcome(extras_type="WD", extras_runs=1),     # illegal (total 3)
        DeliveryOutcome(extras_type="NB", extras_runs=1, runs_off_bat=4),  # illegal (total 8)
        DeliveryOutcome(extras_type="B", extras_runs=1),      # legal 2 (total 9)
        DeliveryOutcome(extras_type="LB", extras_runs=2),     # legal 3 (total 11)
        DeliveryOutcome(runs_off_bat=0),                      # legal 4 (total 11)
        DeliveryOutcome(runs_off_bat=0),                      # legal 5 (total 11)
    ]
    for outcome in first_seven:
        generate_and_commit_ball(db_session, "demo", outcome=outcome)

    # After 5 legal balls + extras, predictions MUST still be pending
    pending_rows = list(db_session.execute(select(Prediction)).scalars().all())
    assert all(p.status == "pending" and p.points is None for p in pending_rows)
    assert client.get("/api/leaderboard").json()["leaderboard"] == []

    # 6th legal ball completes over 1 -> atomic settlement runs with total=11 (includes extras!)
    generate_and_commit_ball(db_session, "demo", outcome=DeliveryOutcome(runs_off_bat=0))

    db_session.expire_all()
    by_user = {p.user_id: p for p in db_session.execute(select(Prediction)).scalars().all()}
    assert by_user[uid_exact].status == "settled"
    assert by_user[uid_exact].actual_runs == 11
    assert by_user[uid_exact].points == 10

    assert by_user[uid_adj].status == "settled"
    assert by_user[uid_adj].actual_runs == 11
    assert by_user[uid_adj].points == 3

    assert by_user[uid_wrong].status == "settled"
    assert by_user[uid_wrong].actual_runs == 11
    assert by_user[uid_wrong].points == 0

    # Both leaderboard endpoints agree
    lb_global = client.get("/api/leaderboard").json()["leaderboard"]
    lb_match = client.get("/api/matches/demo/leaderboard").json()["leaderboard"]
    assert lb_global == lb_match
    assert [(e["rank"], e["name"], e["points"]) for e in lb_global] == [
        (1, "Alice", 10),
        (2, "Bob", 3),
        (3, "Cara", 0),
    ]


def test_innings_isolation_round_rollover_and_voiding_abandoned_overs(
    client: TestClient,
    db_session: Session,
) -> None:
    # Seed a 3-over demo match so 6 dot balls + 10 wickets abandons over 3 mid-over (at 2.4).
    db_session.delete(db_session.get(type(seed_demo_match(db_session, match_id="demo")), "demo"))
    db_session.commit()
    seed_demo_match(db_session, match_id="demo", max_overs=3)

    token, uid = _signup(client, "rounds@example.com", "Round Fan")
    headers = {"Authorization": f"Bearer {token}"}

    # Predict innings 1 over 1 (will complete -> settled)
    assert client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 1, "bucket": "0-5"},
        headers=headers,
    ).status_code == 201
    # Predict innings 1 over 3 (will be abandoned at 2.4 when 10th wicket falls -> void!)
    assert client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 3, "bucket": "6-10"},
        headers=headers,
    ).status_code == 201

    # Complete innings 1 over 1 with 0 runs (6 dot balls) -> settles over 1 (10 pts)
    for _ in range(6):
        generate_and_commit_ball(db_session, "demo", outcome=DeliveryOutcome(runs_off_bat=0))

    # Next 10 wickets: 6 wickets finish over 2, 4 wickets fall in over 3 -> all out at 2.4!
    for _ in range(10):
        generate_and_commit_ball(
            db_session, "demo", outcome=DeliveryOutcome(is_wicket=True, dismissal_type="bowled")
        )

    db_session.expire_all()
    preds_r1 = list(
        db_session.execute(
            select(Prediction).where(Prediction.match_round == 1).order_by(Prediction.over_number)
        ).scalars()
    )
    assert preds_r1[0].over_number == 1 and preds_r1[0].status == "settled" and preds_r1[0].points == 10
    # Over 3 was abandoned after 4 legal balls (innings ended before completion) -> void, NO points!
    assert preds_r1[1].over_number == 3 and preds_r1[1].status == "void" and preds_r1[1].points is None

    # Past innings 1 is locked now that we are in innings 2
    assert (
        client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": 3, "bucket": "0-5"},
            headers=headers,
        ).status_code
        == 409
    )

    # Same user CAN predict innings 2 over 1 (isolated from innings 1 over 1!)
    inn2_pred = client.post(
        "/api/matches/demo/predictions",
        json={"innings": 2, "over": 1, "bucket": "0-5"},
        headers=headers,
    )
    assert inn2_pred.status_code == 201

    # Predict innings 2 over 2 (will never start because target=1 is chased on ball 1!)
    assert client.post(
        "/api/matches/demo/predictions",
        json={"innings": 2, "over": 2, "bucket": "11+"},
        headers=headers,
    ).status_code == 201

    # Single run chases target=1 -> ends innings 2 mid-over AND rolls demo to match_round=2
    _, match = generate_and_commit_ball(
        db_session, "demo", outcome=DeliveryOutcome(runs_off_bat=1)
    )
    assert match.match_round == 2 and match.innings == 1

    db_session.expire_all()
    inn2_rows = list(
        db_session.execute(
            select(Prediction).where(Prediction.match_round == 1, Prediction.innings == 2)
        ).scalars()
    )
    assert all(p.status == "void" and p.points is None for p in inn2_rows)

    # Same user CAN predict match_round=2, innings=1, over=1 (isolated from round 1!)
    round2_pred = client.post(
        "/api/matches/demo/predictions",
        json={"innings": 1, "over": 1, "bucket": "6-10"},
        headers=headers,
    )
    assert round2_pred.status_code == 201
    assert round2_pred.json()["match_round"] == 2

    # Void and pending rows must NOT add points to the leaderboard (only round 1 over 1 = 10 pts)
    lb = client.get("/api/matches/demo/leaderboard").json()["leaderboard"]
    assert len(lb) == 1
    assert lb[0]["user_id"] == uid
    assert lb[0]["points"] == 10
    assert lb[0]["settled_predictions"] == 1


def test_leaderboard_deterministic_ties_and_match_filter(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_demo_match(db_session, match_id="other")
    t_zara, _ = _signup(client, "zara@example.com", "Zara")
    t_amit, _ = _signup(client, "amit@example.com", "Amit")
    t_maya, _ = _signup(client, "maya@example.com", "Maya")

    # Over 1 scores 4 runs ("0-5") -> Zara & Amit both get 10 (exact), Maya gets 3 (adjacent)
    for tok, bucket in ((t_zara, "0-5"), (t_amit, "0-5"), (t_maya, "6-10")):
        assert client.post(
            "/api/matches/demo/predictions",
            json={"innings": 1, "over": 1, "bucket": bucket},
            headers={"Authorization": f"Bearer {tok}"},
        ).status_code == 201

    for _ in range(5):
        generate_and_commit_ball(db_session, "demo", outcome=DeliveryOutcome(runs_off_bat=0))
    generate_and_commit_ball(db_session, "demo", outcome=DeliveryOutcome(runs_off_bat=4))

    # Give Maya 10 pts in "other" match so global differs from demo
    assert client.post(
        "/api/matches/other/predictions",
        json={"innings": 1, "over": 1, "bucket": "0-5"},
        headers={"Authorization": f"Bearer {t_maya}"},
    ).status_code == 201
    for _ in range(6):
        generate_and_commit_ball(db_session, "other", outcome=DeliveryOutcome(runs_off_bat=0))

    demo_lb = client.get("/api/matches/demo/leaderboard").json()["leaderboard"]
    # Competition ranking: Amit & Zara share rank 1 (ordered deterministically by name), Maya is rank 3
    assert [(e["rank"], e["name"], e["points"]) for e in demo_lb] == [
        (1, "Amit", 10),
        (1, "Zara", 10),
        (3, "Maya", 3),
    ]

    global_lb = client.get("/api/leaderboard").json()["leaderboard"]
    assert [(e["rank"], e["name"], e["points"]) for e in global_lb] == [
        (1, "Maya", 13),
        (2, "Amit", 10),
        (2, "Zara", 10),
    ]

    assert client.get("/api/matches/missing/leaderboard").status_code == 404
    assert client.get("/api/leaderboard?matchId=missing").status_code == 404


def test_concurrent_duplicate_predictions_only_one_succeeds(
    client: TestClient,
    db_session_factory: sessionmaker,
) -> None:
    _token, user_id = _signup(client, "racer@example.com", "Racer")

    def submit_once(_i: int) -> str:
        with db_session_factory() as db:
            try:
                create_prediction(
                    db,
                    match_id="demo",
                    user_id=user_id,
                    innings=1,
                    over_number=1,
                    bucket="6-10",
                )
                return "created"
            except DuplicatePredictionError:
                return "duplicate"

    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(submit_once, range(6)))

    assert outcomes.count("created") == 1
    assert outcomes.count("duplicate") == 5
