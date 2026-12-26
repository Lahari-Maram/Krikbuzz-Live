from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager

import pytest
import uvicorn
import websockets
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings
from app.simulator.engine import DeliveryOutcome
from app.simulator.seed import seed_demo_match
from app.simulator.service import generate_and_commit_ball
from app.websocket.broadcaster import InMemoryBroadcaster
from app.websocket.events import build_ball_event


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def _run_uvicorn_server(app: FastAPI) -> Generator[str, None, None]:
    """Run the real FastAPI app on a free localhost port in a background thread."""
    port = _find_free_port()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        ws="websockets",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.monotonic() + 5.0
    while not server.started:
        if time.monotonic() > deadline:
            server.should_exit = True
            raise RuntimeError("Uvicorn test server failed to start in time.")
        time.sleep(0.02)

    try:
        yield f"ws://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def _commit_and_publish(
    session_factory: sessionmaker,
    broadcaster: InMemoryBroadcaster,
    match_id: str,
    runs: int = 1,
):
    with session_factory() as db:
        ball, _ = generate_and_commit_ball(
            db,
            match_id,
            outcome=DeliveryOutcome(runs_off_bat=runs),
            on_ball_committed=lambda b, _m: broadcaster.publish(b.match_id, build_ball_event(b)),
        )
        return ball


def test_ws_rejects_invalid_match_and_malformed_cursor(client: TestClient) -> None:
    # Missing matchId
    with pytest.raises(WebSocketDisconnect) as exc_missing:
        with client.websocket_connect("/ws"):
            pass
    assert exc_missing.value.code == 1008

    # Nonexistent matchId
    with pytest.raises(WebSocketDisconnect) as exc_unknown:
        with client.websocket_connect("/ws?matchId=no-such-match&since=0"):
            pass
    assert exc_unknown.value.code == 1008

    # Non-numeric since cursor
    with pytest.raises(WebSocketDisconnect) as exc_alpha:
        with client.websocket_connect("/ws?matchId=demo&since=abc"):
            pass
    assert exc_alpha.value.code == 1008

    # Negative since cursor
    with pytest.raises(WebSocketDisconnect) as exc_neg:
        with client.websocket_connect("/ws?matchId=demo&since=-3"):
            pass
    assert exc_neg.value.code == 1008


def test_ws_event_format_arbitrary_cursor_and_cleanup(
    app: FastAPI,
    client: TestClient,
    db_session: Session,
) -> None:
    for runs in (0, 1, 2, 4, 6):
        generate_and_commit_ball(db_session, "demo", outcome=DeliveryOutcome(runs_off_bat=runs))

    broadcaster: InMemoryBroadcaster = app.state.broadcaster
    assert broadcaster.subscriber_count("demo") == 0

    with client.websocket_connect("/ws?matchId=demo&since=2") as ws:
        received = [ws.receive_json() for _ in range(3)]
        assert [m["type"] for m in received] == ["ball", "ball", "ball"]
        assert [m["seq"] for m in received] == [3, 4, 5]
        # Verify complete persisted ball data included
        first_ball = received[0]["ball"]
        assert first_ball["seq"] == 3
        assert first_ball["match_id"] == "demo"
        assert first_ball["runs_off_bat"] == 2
        assert first_ball["is_legal"] is True
        assert "created_at" in first_ball
        assert broadcaster.subscriber_count("demo") == 1

    # Disconnecting must clean up the subscriber reference
    deadline = time.monotonic() + 2.0
    while broadcaster.subscriber_count("demo") != 0 and time.monotonic() < deadline:
        time.sleep(0.02)
    assert broadcaster.subscriber_count("demo") == 0


def test_ws_live_broadcast_match_isolation_and_reconnect_replay(
    app: FastAPI,
    db_session_factory: sessionmaker,
) -> None:
    with db_session_factory() as db:
        seed_demo_match(db, match_id="demo")
        seed_demo_match(db, match_id="match-b")

    broadcaster: InMemoryBroadcaster = app.state.broadcaster

    async def scenario() -> None:
        with _run_uvicorn_server(app) as ws_base:
            async with (
                websockets.connect(f"{ws_base}/ws?matchId=demo&since=0") as c_demo_1,
                websockets.connect(f"{ws_base}/ws?matchId=demo&since=0") as c_demo_2,
                websockets.connect(f"{ws_base}/ws?matchId=match-b&since=0") as c_other,
            ):
                # Wait until all 3 subscriptions are registered
                deadline = time.monotonic() + 2.0
                while (
                    broadcaster.subscriber_count("demo") != 2
                    or broadcaster.subscriber_count("match-b") != 1
                ) and time.monotonic() < deadline:
                    await asyncio.sleep(0.01)

                # Publish 2 balls to demo and 1 ball to match-b
                _commit_and_publish(db_session_factory, broadcaster, "demo", runs=1)
                _commit_and_publish(db_session_factory, broadcaster, "demo", runs=4)
                _commit_and_publish(db_session_factory, broadcaster, "match-b", runs=6)

                d1 = [json.loads(await asyncio.wait_for(c_demo_1.recv(), 2.0)) for _ in range(2)]
                d2 = [json.loads(await asyncio.wait_for(c_demo_2.recv(), 2.0)) for _ in range(2)]
                ob = json.loads(await asyncio.wait_for(c_other.recv(), 2.0))

                assert [m["seq"] for m in d1] == [1, 2]
                assert [m["seq"] for m in d2] == [1, 2]
                assert all(m["ball"]["match_id"] == "demo" for m in d1 + d2)
                assert ob["seq"] == 1
                assert ob["ball"]["match_id"] == "match-b"

                # Confirm match-b ball did NOT leak into demo clients
                with pytest.raises(asyncio.TimeoutError):
                    await asyncio.wait_for(c_demo_1.recv(), timeout=0.15)

                # Disconnect c_demo_2, commit 3 more balls to demo, then reconnect with since=2
                await c_demo_2.close()
                for runs in (0, 2, 6):
                    _commit_and_publish(db_session_factory, broadcaster, "demo", runs=runs)

                # Existing client receives 3, 4, 5 live
                live_seqs = [
                    json.loads(await asyncio.wait_for(c_demo_1.recv(), 2.0))["seq"]
                    for _ in range(3)
                ]
                assert live_seqs == [3, 4, 5]

                # Reconnecting client replays 3, 4, 5 then seamlessly receives live ball 6
                async with websockets.connect(f"{ws_base}/ws?matchId=demo&since=2") as reconnected:
                    replayed = [
                        json.loads(await asyncio.wait_for(reconnected.recv(), 2.0))["seq"]
                        for _ in range(3)
                    ]
                    assert replayed == [3, 4, 5]

                    _commit_and_publish(db_session_factory, broadcaster, "demo", runs=1)
                    live_6 = json.loads(await asyncio.wait_for(reconnected.recv(), 2.0))
                    assert live_6["seq"] == 6

        deadline = time.monotonic() + 2.0
        while broadcaster.subscriber_count() != 0 and time.monotonic() < deadline:
            await asyncio.sleep(0.02)
        assert broadcaster.subscriber_count() == 0

    asyncio.run(scenario())


def test_ws_subscribe_replay_race_and_duplicate_prevention(
    app: FastAPI,
    test_settings: Settings,
    db_session_factory: sessionmaker,
) -> None:
    # Small replay batch size forces multiple DB batches so we can inject commits mid-replay.
    app.state.settings = test_settings.model_copy(update={"ws_replay_batch_size": 2})
    broadcaster: InMemoryBroadcaster = app.state.broadcaster

    with db_session_factory() as db:
        seed_demo_match(db, match_id="demo")
        for _ in range(5):
            generate_and_commit_ball(db, "demo", outcome=DeliveryOutcome(runs_off_bat=1))

    injected = {"done": False}

    async def inject_concurrent_commits(cursor: int) -> None:
        if not injected["done"] and cursor >= 2:
            injected["done"] = True
            # Commit & publish balls 6, 7, 8 WHILE replay is still in progress!
            _commit_and_publish(db_session_factory, broadcaster, "demo", runs=2)
            _commit_and_publish(db_session_factory, broadcaster, "demo", runs=4)
            _commit_and_publish(db_session_factory, broadcaster, "demo", runs=6)
            # Also push duplicate seq=2 and out-of-order seq=5 into live buffer to verify dedupe.
            with db_session_factory() as db:
                b2 = generate_and_commit_ball  # unused lint guard
                del b2
                from app.balls.service import get_balls_since

                existing = get_balls_since(db, "demo", since_seq=0, limit=10)
                broadcaster.publish("demo", build_ball_event(existing[1]))  # seq=2 dup
                broadcaster.publish("demo", build_ball_event(existing[4]))  # seq=5 dup

    app.state.ws_after_replay_batch_hook = inject_concurrent_commits

    async def scenario() -> None:
        with _run_uvicorn_server(app) as ws_base:
            async with websockets.connect(f"{ws_base}/ws?matchId=demo&since=0") as ws:
                received_seqs = [
                    json.loads(await asyncio.wait_for(ws.recv(), 2.0))["seq"]
                    for _ in range(8)
                ]
                assert received_seqs == [1, 2, 3, 4, 5, 6, 7, 8]
                # Ensure no duplicate seq=8 or stray dup arrived
                with pytest.raises(asyncio.TimeoutError):
                    await asyncio.wait_for(ws.recv(), timeout=0.15)

    asyncio.run(scenario())


def test_ws_queue_overflow_recovers_via_db_catch_up_with_no_loss(
    app: FastAPI,
    test_settings: Settings,
    db_session_factory: sessionmaker,
) -> None:
    # Force tiny bounded queue (maxsize=2) and small replay batch size to trigger overflow.
    app.state.settings = test_settings.model_copy(update={"ws_replay_batch_size": 2})
    tiny_broadcaster = InMemoryBroadcaster(max_queue_size=2)
    app.state.broadcaster = tiny_broadcaster

    with db_session_factory() as db:
        seed_demo_match(db, match_id="demo")
        for _ in range(4):
            generate_and_commit_ball(db, "demo", outcome=DeliveryOutcome(runs_off_bat=1))

    overflow_triggered = {"done": False}

    async def flood_during_replay(cursor: int) -> None:
        if not overflow_triggered["done"] and cursor >= 2:
            overflow_triggered["done"] = True
            # Commit & publish 6 balls into a queue of maxsize=2 -> guarantees overflow!
            for _ in range(6):
                _commit_and_publish(db_session_factory, tiny_broadcaster, "demo", runs=1)

    app.state.ws_after_replay_batch_hook = flood_during_replay

    async def scenario() -> None:
        with _run_uvicorn_server(app) as ws_base:
            async with websockets.connect(f"{ws_base}/ws?matchId=demo&since=0") as ws:
                seqs = [
                    json.loads(await asyncio.wait_for(ws.recv(), 2.0))["seq"]
                    for _ in range(10)
                ]
                # Every single ball 1..10 delivered strictly ascending with zero loss or duplicates
                assert seqs == list(range(1, 11))

    asyncio.run(scenario())


def test_ws_50_concurrent_clients_receive_replay_and_live_balls(
    app: FastAPI,
    db_session_factory: sessionmaker,
) -> None:
    num_clients = 50
    broadcaster: InMemoryBroadcaster = app.state.broadcaster

    with db_session_factory() as db:
        seed_demo_match(db, match_id="demo")
        for _ in range(3):
            generate_and_commit_ball(db, "demo", outcome=DeliveryOutcome(runs_off_bat=1))

    async def client_task(ws_base: str, expected_total: int) -> list[int]:
        async with websockets.connect(f"{ws_base}/ws?matchId=demo&since=0") as ws:
            seqs: list[int] = []
            while len(seqs) < expected_total:
                msg = json.loads(await asyncio.wait_for(ws.recv(), 5.0))
                assert msg["type"] == "ball"
                seqs.append(msg["seq"])
            return seqs

    async def scenario() -> None:
        with _run_uvicorn_server(app) as ws_base:
            tasks = [
                asyncio.create_task(client_task(ws_base, expected_total=6))
                for _ in range(num_clients)
            ]

            # Wait until all 50 clients are subscribed
            deadline = time.monotonic() + 5.0
            while broadcaster.subscriber_count("demo") < num_clients:
                if time.monotonic() > deadline:
                    raise AssertionError(
                        f"Only {broadcaster.subscriber_count('demo')}/{num_clients} clients connected."
                    )
                await asyncio.sleep(0.02)

            # Broadcast 3 live deliveries to all 50 connected fans
            start = time.monotonic()
            for runs in (2, 4, 6):
                _commit_and_publish(db_session_factory, broadcaster, "demo", runs=runs)

            results = await asyncio.gather(*tasks)
            elapsed = time.monotonic() - start
            assert elapsed < 3.0, f"Broadcast to {num_clients} clients took too long: {elapsed:.2f}s"
            for seqs in results:
                assert seqs == [1, 2, 3, 4, 5, 6]

        # Confirm full disconnect cleanup after all 50 clients close
        cleanup_deadline = time.monotonic() + 3.0
        while broadcaster.subscriber_count("demo") != 0 and time.monotonic() < cleanup_deadline:
            await asyncio.sleep(0.02)
        assert broadcaster.subscriber_count("demo") == 0

    asyncio.run(scenario())
