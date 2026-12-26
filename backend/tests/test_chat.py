from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.moderation import (
    GeminiChatModerationProvider,
    ModerationDecision,
    ModerationUnavailableError,
)
from app.chat.service import RateLimitExceededError, check_and_record_chat_rate_limit
from app.core.config import Settings, get_settings
from app.models.chat import ChatMessage
from app.simulator.engine import DeliveryOutcome
from app.simulator.seed import seed_demo_match
from app.simulator.service import generate_and_commit_ball


class _StubModerationProvider:
    def __init__(self, decision: ModerationDecision | Exception) -> None:
        self.decision = decision
        self.calls: list[str] = []

    async def moderate(self, text: str) -> ModerationDecision:
        self.calls.append(text)
        if isinstance(self.decision, Exception):
            raise self.decision
        return self.decision


def _signup(client: TestClient, email: str, name: str) -> tuple[str, str]:
    resp = client.post(
        "/api/auth/signup",
        json={"email": email, "password": "StrongPassword123!", "name": name},
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["token"], data["user"]["id"]


def test_chat_requires_auth_and_validates_payload(
    app: FastAPI,
    client: TestClient,
) -> None:
    app.state.moderation_provider = _StubModerationProvider(
        ModerationDecision(allowed=True, reason="Safe.", source="gemini")
    )

    # Unauthenticated -> 401
    assert (
        client.post("/api/matches/demo/chat", json={"text": "Nice shot!"}).status_code
        == 401
    )

    token, _ = _signup(client, "chatval@example.com", "Chat Fan")
    headers = {"Authorization": f"Bearer {token}"}

    # Empty, whitespace-only, and oversized messages -> 422
    assert client.post("/api/matches/demo/chat", json={"text": ""}, headers=headers).status_code == 422
    assert client.post("/api/matches/demo/chat", json={"text": "   \t\n  "}, headers=headers).status_code == 422
    assert client.post("/api/matches/demo/chat", json={"text": "a" * 501}, headers=headers).status_code == 422

    # Unknown match -> 404
    assert (
        client.post("/api/matches/no-such-match/chat", json={"text": "Hello!"}, headers=headers).status_code
        == 404
    )
    assert client.get("/api/matches/no-such-match/chat").status_code == 404


def test_chat_rate_limit_5_per_10_seconds_and_per_user_isolation(
    app: FastAPI,
    client: TestClient,
    db_session: Session,
) -> None:
    app.state.moderation_provider = _StubModerationProvider(
        ModerationDecision(allowed=True, reason="Safe.", source="gemini")
    )

    tok_a, _ = _signup(client, "spammer@example.com", "Spammer")
    tok_b, _ = _signup(client, "otherfan@example.com", "Other Fan")
    headers_a = {"Authorization": f"Bearer {tok_a}"}
    headers_b = {"Authorization": f"Bearer {tok_b}"}

    for i in range(1, 6):
        resp = client.post("/api/matches/demo/chat", json={"text": f"Message {i}"}, headers=headers_a)
        assert resp.status_code == 201

    # 6th message within 10s -> 429 with Retry-After header
    blocked = client.post("/api/matches/demo/chat", json={"text": "Message 6"}, headers=headers_a)
    assert blocked.status_code == 429
    assert "retry-after" in {k.lower() for k in blocked.headers.keys()}

    # Different user is NOT affected
    other_ok = client.post("/api/matches/demo/chat", json={"text": "Great over!"}, headers=headers_b)
    assert other_ok.status_code == 201

    # Confirm only 6 approved messages stored (not the 429-blocked 7th)
    total = db_session.execute(select(func.count(ChatMessage.id))).scalar_one()
    assert total == 6


def test_concurrent_rate_limit_allows_exact_five(
    client: TestClient,
    db_session_factory: sessionmaker,
) -> None:
    _token, user_id = _signup(client, "conc@example.com", "Concurrent Fan")
    fixed_now = datetime.now(timezone.utc)

    def attempt(i: int) -> str:
        with db_session_factory() as db:
            try:
                check_and_record_chat_rate_limit(
                    db,
                    user_id=user_id,
                    match_id="demo",
                    max_messages=5,
                    window_seconds=10,
                    now=fixed_now + timedelta(milliseconds=i),
                )
                return "allowed"
            except RateLimitExceededError:
                return "limited"

    with ThreadPoolExecutor(max_workers=10) as pool:
        outcomes = list(pool.map(attempt, range(10)))

    assert outcomes.count("allowed") == 5
    assert outcomes.count("limited") == 5


@pytest.mark.parametrize(
    "abusive_text",
    [
        "I will kill you after the match",
        "shut the fuck up loser",
        "you are a pathetic retard",
        "send nudes right now",
    ],
)
def test_local_safety_filter_blocks_without_calling_gemini_or_storing(
    app: FastAPI,
    client: TestClient,
    db_session: Session,
    abusive_text: str,
) -> None:
    stub = _StubModerationProvider(
        ModerationDecision(allowed=True, reason="Would approve.", source="gemini")
    )
    app.state.moderation_provider = stub

    token, _ = _signup(client, "modlocal@example.com", "Local Mod User")
    resp = client.post(
        "/api/matches/demo/chat",
        json={"text": abusive_text},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert stub.calls == [], "Local safety filter must short-circuit before calling Gemini."
    assert db_session.execute(select(func.count(ChatMessage.id))).scalar_one() == 0


def test_gemini_moderation_mocked_approve_reject_and_no_key_leak(
    app: FastAPI,
    client: TestClient,
    db_session: Session,
) -> None:
    fake_secret_key = "SUPER-SECRET-TEST-KEY-987654"
    seen_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append(request)
        # Ensure API key is sent in header, NEVER in URL query string
        assert fake_secret_key not in str(request.url)
        assert request.headers.get("x-goog-api-key") == fake_secret_key

        payload = json.loads(request.content.decode("utf-8"))
        text = payload["contents"][0]["parts"][0]["text"]
        if "subtle insult" in text.lower():
            verdict = {"allowed": False, "reason": "Disrespectful harassment."}
        else:
            verdict = {"allowed": True, "reason": "Safe cricket excitement."}
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(verdict)}]}}]},
        )

    app.state.moderation_provider = GeminiChatModerationProvider(
        api_key=fake_secret_key,
        model="gemini-2.0-flash",
        timeout_seconds=3.0,
        transport=httpx.MockTransport(handler),
    )

    token, uid = _signup(client, "geminifan@example.com", "Gemini Fan")
    headers = {"Authorization": f"Bearer {token}"}

    # Approved message
    ok = client.post(
        "/api/matches/demo/chat",
        json={"text": "What a fantastic six! Kill the chase, India!"},
        headers=headers,
    )
    assert ok.status_code == 201
    saved = ok.json()
    assert saved["match_id"] == "demo"
    assert saved["user_id"] == uid
    assert saved["user_name"] == "Gemini Fan"
    assert saved["text"] == "What a fantastic six! Kill the chase, India!"
    assert fake_secret_key not in ok.text

    # Rejected by Gemini (not caught by local filter)
    rejected = client.post(
        "/api/matches/demo/chat",
        json={"text": "This subtle insult targets another fan."},
        headers=headers,
    )
    assert rejected.status_code == 422
    assert fake_secret_key not in rejected.text

    # Only approved message stored
    rows = list(db_session.execute(select(ChatMessage)).scalars().all())
    assert len(rows) == 1
    assert rows[0].text == "What a fantastic six! Kill the chase, India!"
    assert len(seen_requests) == 2


def test_gemini_timeout_or_unavailable_fails_closed_in_strict_mode(
    app: FastAPI,
    client: TestClient,
    db_session: Session,
) -> None:
    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Simulated Gemini timeout")

    app.state.moderation_provider = GeminiChatModerationProvider(
        api_key="test-key-never-exposed",
        timeout_seconds=1.0,
        transport=httpx.MockTransport(timeout_handler),
    )

    token, _ = _signup(client, "strictfan@example.com", "Strict Fan")
    resp = client.post(
        "/api/matches/demo/chat",
        json={"text": "Hello cricket fans!"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 503
    assert "test-key-never-exposed" not in resp.text
    assert db_session.execute(select(func.count(ChatMessage.id))).scalar_one() == 0

    # Missing API key in strict mode also fails closed with 503
    app.state.moderation_provider = GeminiChatModerationProvider(api_key=None)
    missing_key_resp = client.post(
        "/api/matches/demo/chat",
        json={"text": "Another message"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert missing_key_resp.status_code == 503
    assert db_session.execute(select(func.count(ChatMessage.id))).scalar_one() == 0


def test_local_only_mode_works_in_dev_and_is_forbidden_in_production(
    app: FastAPI,
    client: TestClient,
    test_settings: Settings,
) -> None:
    # Forbidden in production!
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret="s" * 40,
            cors_origins="https://krikbuzz.example.com",
            chat_moderation_fail_mode="local_only",
        )

    dev_settings = test_settings.model_copy(update={"chat_moderation_fail_mode": "local_only"})
    app.state.settings = dev_settings
    app.dependency_overrides[get_settings] = lambda: dev_settings
    app.state.moderation_provider = _StubModerationProvider(
        ModerationUnavailableError("Gemini down.")
    )

    token, _ = _signup(client, "devfan@example.com", "Dev Fan")
    headers = {"Authorization": f"Bearer {token}"}

    # Clean message passes in explicit dev local_only mode
    ok = client.post("/api/matches/demo/chat", json={"text": "Awesome boundary!"}, headers=headers)
    assert ok.status_code == 201

    # Abusive message is STILL blocked with 422 by local filter
    bad = client.post(
        "/api/matches/demo/chat",
        json={"text": "I will kill you"},
        headers=headers,
    )
    assert bad.status_code == 422


def test_chat_match_isolation_and_non_blocking_ball_commit(
    app: FastAPI,
    client: TestClient,
    db_session: Session,
) -> None:
    seed_demo_match(db_session, match_id="match-b")
    app.state.moderation_provider = _StubModerationProvider(
        ModerationDecision(allowed=True, reason="Safe.", source="gemini")
    )

    token, _ = _signup(client, "isofan@example.com", "Iso Fan")
    headers = {"Authorization": f"Bearer {token}"}

    assert client.post("/api/matches/demo/chat", json={"text": "Go Demo!"}, headers=headers).status_code == 201
    assert client.post("/api/matches/match-b/chat", json={"text": "Go Match B!"}, headers=headers).status_code == 201

    demo_msgs = client.get("/api/matches/demo/chat").json()["messages"]
    b_msgs = client.get("/api/matches/match-b/chat").json()["messages"]
    assert [m["text"] for m in demo_msgs] == ["Go Demo!"]
    assert [m["text"] for m in b_msgs] == ["Go Match B!"]

    # Confirm simulator commits unaffected by slow moderation provider
    class _SlowProvider:
        async def moderate(self, text: str) -> ModerationDecision:
            await asyncio.sleep(0.5)
            return ModerationDecision(allowed=True, reason="Safe.", source="gemini")

    app.state.moderation_provider = _SlowProvider()
    ball, _ = generate_and_commit_ball(db_session, "demo", outcome=DeliveryOutcome(runs_off_bat=6))
    assert ball.seq == 1
