from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, normalize_database_url
from app.models.user import User


def test_normalize_database_url() -> None:
    assert (
        normalize_database_url("postgres://user:pass@host:5432/db")
        == "postgresql://user:pass@host:5432/db"
    )
    assert (
        normalize_database_url("postgresql://user:pass@host:5432/db")
        == "postgresql://user:pass@host:5432/db"
    )
    assert normalize_database_url("sqlite:///./local.db") == "sqlite:///./local.db"


def test_production_env_validation() -> None:
    # Missing secret rejected
    with pytest.raises(ValidationError):
        Settings(app_env="production", jwt_secret="")

    # Too-short secret rejected
    with pytest.raises(ValidationError):
        Settings(app_env="production", jwt_secret="short-secret")

    # Wildcard CORS rejected in production
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret="s" * 40,
            cors_origins="*",
        )

    # Partial admin credentials rejected
    with pytest.raises(ValidationError):
        Settings(
            app_env="test",
            jwt_secret="s" * 40,
            admin_email="only-email@example.com",
        )

    # Valid production config accepted
    prod = Settings(
        app_env="production",
        database_url="postgres://u:p@db:5432/krikbuzz",
        jwt_secret="s" * 40,
        cors_origins="https://krikbuzz.example.com",
    )
    assert prod.database_url == "postgresql://u:p@db:5432/krikbuzz"
    assert prod.cors_origins_list == ["https://krikbuzz.example.com"]


def test_user_role_check_constraint_enforced(db_session: Session) -> None:
    invalid_user = User(
        email="badrole@example.com",
        name="Bad Role",
        password_hash="hashed",
        role="superadmin",
    )
    db_session.add(invalid_user)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_alembic_upgrade_and_downgrade_sqlite(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "migration_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert {
            "users",
            "matches",
            "balls",
            "simulator_leases",
            "predictions",
            "chat_messages",
            "rate_limit_events",
            "ball_commentaries",
        }.issubset(tables)
        user_indexes = {idx["name"] for idx in inspector.get_indexes("users")}
        assert "ix_users_email" in user_indexes
        ball_indexes = {idx["name"] for idx in inspector.get_indexes("balls")}
        assert "ix_balls_match_round_innings_over" in ball_indexes
        pred_indexes = {idx["name"] for idx in inspector.get_indexes("predictions")}
        assert "ix_predictions_settlement_lookup" in pred_indexes
        assert "ix_predictions_leaderboard" in pred_indexes
        chat_indexes = {idx["name"] for idx in inspector.get_indexes("chat_messages")}
        assert "ix_chat_messages_match_created" in chat_indexes
        rl_indexes = {idx["name"] for idx in inspector.get_indexes("rate_limit_events")}
        assert "ix_rate_limit_user_scope_created" in rl_indexes
        comm_indexes = {idx["name"] for idx in inspector.get_indexes("ball_commentaries")}
        assert "ix_ball_commentaries_match_seq" in comm_indexes
    finally:
        engine.dispose()

    command.downgrade(cfg, "base")
    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert {
            "users",
            "matches",
            "balls",
            "simulator_leases",
            "predictions",
            "chat_messages",
            "rate_limit_events",
            "ball_commentaries",
        }.isdisjoint(tables)
    finally:
        engine.dispose()
