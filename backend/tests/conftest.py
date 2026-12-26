from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.auth.dependencies import require_admin
from app.core.config import Settings, get_settings
from app.database.base import Base
from app.database.session import create_db_engine, get_db
from app.main import create_app
from app.models import (  # noqa: F401 - register metadata
    Ball,
    BallCommentary,
    ChatMessage,
    Match,
    Prediction,
    RateLimitEvent,
    SimulatorLease,
    User,
)


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_krikbuzz.db"
    return Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        jwt_secret="t" * 48,
        jwt_algorithm="HS256",
        jwt_expire_minutes=60,
        cors_origins="http://localhost:5173",
        simulator_enabled=False,
    )


@pytest.fixture()
def db_engine(test_settings: Settings) -> Generator[Engine, None, None]:
    engine = create_db_engine(test_settings.database_url)
    Base.metadata.create_all(bind=engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def db_session_factory(db_engine: Engine) -> sessionmaker:
    return sessionmaker(
        bind=db_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


@pytest.fixture()
def db_session(db_session_factory: sessionmaker) -> Generator[Session, None, None]:
    session = db_session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def app(
    test_settings: Settings,
    db_session_factory: sessionmaker,
    db_engine: Engine,
) -> FastAPI:
    application = create_app(
        settings_override=test_settings,
        session_factory_override=db_session_factory,
        engine_override=db_engine,
    )

    def override_get_settings() -> Settings:
        return test_settings

    def override_get_db() -> Generator[Session, None, None]:
        session = db_session_factory()
        try:
            yield session
        finally:
            session.close()

    application.dependency_overrides[get_settings] = override_get_settings
    application.dependency_overrides[get_db] = override_get_db

    # Test-only route exercising the real require_admin dependency prior to Phase 2.
    @application.get("/__test__/admin-only")
    def _admin_only_probe(admin_user: User = Depends(require_admin)) -> dict[str, str]:
        return {"ok": "true", "role": admin_user.role, "email": admin_user.email}

    return application


@pytest.fixture()
def client(app: FastAPI) -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client
