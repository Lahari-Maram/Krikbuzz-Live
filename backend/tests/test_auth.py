from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.users.seed import seed_admin_user


def test_signup_creates_fan_with_hashed_password(
    client: TestClient,
    db_session: Session,
) -> None:
    response = client.post(
        "/api/auth/signup",
        json={
            "email": "Virat@Example.com",
            "password": "StrongPassword123!",
            "name": "Virat Fan",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert set(body.keys()) == {"token", "user"}
    assert isinstance(body["token"], str) and len(body["token"]) > 20

    user_data = body["user"]
    assert user_data["email"] == "virat@example.com"
    assert user_data["name"] == "Virat Fan"
    assert user_data["role"] == "fan"
    assert "password" not in user_data
    assert "password_hash" not in user_data

    db_user = db_session.execute(
        select(User).where(User.email == "virat@example.com")
    ).scalar_one()
    assert db_user.password_hash != "StrongPassword123!"
    assert db_user.password_hash.startswith("$2")
    assert verify_password("StrongPassword123!", db_user.password_hash) is True
    assert verify_password("wrong-password", db_user.password_hash) is False


def test_signup_ignores_client_supplied_admin_role(
    client: TestClient,
    db_session: Session,
) -> None:
    response = client.post(
        "/api/auth/signup",
        json={
            "email": "sneaky@example.com",
            "password": "StrongPassword123!",
            "name": "Sneaky User",
            "role": "admin",
        },
    )
    assert response.status_code == 201
    assert response.json()["user"]["role"] == "fan"

    db_user = db_session.execute(
        select(User).where(User.email == "sneaky@example.com")
    ).scalar_one()
    assert db_user.role == "fan"


def test_signup_duplicate_email_returns_409(client: TestClient) -> None:
    payload = {
        "email": "dup@example.com",
        "password": "StrongPassword123!",
        "name": "First User",
    }
    first = client.post("/api/auth/signup", json=payload)
    assert first.status_code == 201

    second = client.post(
        "/api/auth/signup",
        json={**payload, "email": "DUP@example.com", "name": "Second User"},
    )
    assert second.status_code == 409


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"email": "not-an-email", "password": "StrongPassword123!", "name": "Bad"},
        {"email": "short@example.com", "password": "short", "name": "Bad"},
        {"email": "blank@example.com", "password": "StrongPassword123!", "name": "   "},
        {"email": "long@example.com", "password": "a" * 73, "name": "Bad"},
    ],
)
def test_signup_validation_errors(client: TestClient, bad_payload: dict[str, str]) -> None:
    response = client.post("/api/auth/signup", json=bad_payload)
    assert response.status_code == 422


def test_login_success_and_invalid_credentials(client: TestClient) -> None:
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": "rohit@example.com",
            "password": "CorrectPassword1!",
            "name": "Rohit Fan",
        },
    )
    assert signup.status_code == 201

    login_ok = client.post(
        "/api/auth/login",
        json={"email": "ROHIT@example.com", "password": "CorrectPassword1!"},
    )
    assert login_ok.status_code == 200
    body = login_ok.json()
    assert set(body.keys()) == {"token", "user"}
    assert body["user"]["email"] == "rohit@example.com"
    assert body["user"]["role"] == "fan"

    wrong_pw = client.post(
        "/api/auth/login",
        json={"email": "rohit@example.com", "password": "WrongPassword!"},
    )
    assert wrong_pw.status_code == 401

    unknown_email = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "CorrectPassword1!"},
    )
    assert unknown_email.status_code == 401


def test_jwt_authentication_checks(
    client: TestClient,
    test_settings: Settings,
    db_session: Session,
) -> None:
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": "jwt@example.com",
            "password": "StrongPassword123!",
            "name": "JWT User",
        },
    )
    token = signup.json()["token"]
    user_id = signup.json()["user"]["id"]

    # Valid token
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "jwt@example.com"

    # Missing header
    assert client.get("/api/auth/me").status_code == 401

    # Wrong auth scheme
    assert (
        client.get("/api/auth/me", headers={"Authorization": f"Basic {token}"}).status_code
        == 401
    )

    # Malformed token
    assert (
        client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code
        == 401
    )

    # Signed with a different secret
    wrong_secret_settings = test_settings.model_copy(update={"jwt_secret": "x" * 48})
    forged_token = create_access_token(user_id, "admin", wrong_secret_settings)
    assert (
        client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {forged_token}"},
        ).status_code
        == 401
    )

    # Expired token
    expired_token = create_access_token(
        user_id,
        "fan",
        test_settings,
        expires_delta=timedelta(minutes=-5),
    )
    assert (
        client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {expired_token}"},
        ).status_code
        == 401
    )

    # Token for non-existent user
    ghost_token = create_access_token("missing-user-id", "admin", test_settings)
    assert (
        client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {ghost_token}"},
        ).status_code
        == 401
    )

    # Claimed admin role inside JWT does not override DB fan role
    spoofed_role_token = create_access_token(user_id, "admin", test_settings)
    me_spoofed = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {spoofed_role_token}"},
    )
    assert me_spoofed.status_code == 200
    assert me_spoofed.json()["role"] == "fan"
    assert (
        client.get(
            "/__test__/admin-only",
            headers={"Authorization": f"Bearer {spoofed_role_token}"},
        ).status_code
        == 403
    )

    # Confirm DB still holds fan
    assert db_session.get(User, user_id).role == "fan"


def test_fan_and_admin_authorization_and_live_revocation(
    client: TestClient,
    test_settings: Settings,
    db_session: Session,
) -> None:
    # Unauthenticated -> 401
    assert client.get("/__test__/admin-only").status_code == 401

    # Fan -> 403
    fan_signup = client.post(
        "/api/auth/signup",
        json={
            "email": "fan@example.com",
            "password": "StrongPassword123!",
            "name": "Regular Fan",
        },
    )
    fan_token = fan_signup.json()["token"]
    assert (
        client.get(
            "/__test__/admin-only",
            headers={"Authorization": f"Bearer {fan_token}"},
        ).status_code
        == 403
    )

    # Seeded admin -> 200
    admin_settings = test_settings.model_copy(
        update={
            "admin_email": "admin@example.com",
            "admin_password": "AdminStrongPassword1!",
            "admin_name": "Match Admin",
        }
    )
    seeded = seed_admin_user(db_session, admin_settings)
    assert seeded is not None and seeded.role == "admin"

    admin_login = client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "AdminStrongPassword1!"},
    )
    assert admin_login.status_code == 200
    admin_token = admin_login.json()["token"]
    assert admin_login.json()["user"]["role"] == "admin"

    admin_access = client.get(
        "/__test__/admin-only",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_access.status_code == 200
    assert admin_access.json()["role"] == "admin"

    # Demoting the user in DB revokes admin access immediately, even with old token.
    seeded.role = "fan"
    db_session.commit()
    assert (
        client.get(
            "/__test__/admin-only",
            headers={"Authorization": f"Bearer {admin_token}"},
        ).status_code
        == 403
    )


def test_seed_admin_behavior(test_settings: Settings, db_session: Session) -> None:
    # Skipped cleanly when unset
    assert seed_admin_user(db_session, test_settings) is None

    # Creates admin when configured
    admin_settings = test_settings.model_copy(
        update={
            "admin_email": "boss@example.com",
            "admin_password": "SeedPassword123!",
            "admin_name": "Boss Admin",
        }
    )
    created = seed_admin_user(db_session, admin_settings)
    assert created is not None
    assert created.role == "admin"
    assert created.email == "boss@example.com"
    assert verify_password("SeedPassword123!", created.password_hash) is True

    # Idempotent on repeat run
    second = seed_admin_user(db_session, admin_settings)
    assert second is not None and second.id == created.id

    # Promotes existing fan without overwriting their password
    fan = User(
        email="promote@example.com",
        name="Promotee",
        password_hash=hash_password("OriginalPass123!"),
        role="fan",
    )
    db_session.add(fan)
    db_session.commit()

    promote_settings = test_settings.model_copy(
        update={
            "admin_email": "promote@example.com",
            "admin_password": "DifferentSeedPassword!",
        }
    )
    promoted = seed_admin_user(db_session, promote_settings)
    assert promoted is not None and promoted.role == "admin"
    assert verify_password("OriginalPass123!", promoted.password_hash) is True
