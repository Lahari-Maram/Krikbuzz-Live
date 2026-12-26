from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.ask import AskMatchProvider, GeminiAskMatchProvider
from app.ai.commentary import CommentaryProvider, GeminiCommentaryProvider
from app.ai.moderation import ChatModerationProvider, GeminiChatModerationProvider
from app.api.ask import router as ask_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.commentary import router as commentary_router
from app.api.health import router as health_router
from app.api.matches import router as matches_router
from app.api.predictions import router as predictions_router
from app.api.websocket import router as websocket_router
from app.commentary.service import CommentaryDispatcher
from app.core.config import get_settings
from app.database.base import Base
from app.database.session import SessionLocal, engine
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
from app.simulator.seed import seed_demo_match
from app.simulator.worker import SimulatorWorker
from app.users.seed import seed_admin_user
from app.websocket.broadcaster import InMemoryBroadcaster, RealtimeBroadcaster
from app.websocket.events import build_ball_event

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = getattr(app.state, "settings", None) or get_settings()
    session_factory = getattr(app.state, "session_factory", None) or SessionLocal
    db_engine = getattr(app.state, "engine", None) or engine
    broadcaster: RealtimeBroadcaster = app.state.broadcaster
    running_loop = asyncio.get_running_loop()
    broadcaster.bind_loop(running_loop)

    commentary_dispatcher = CommentaryDispatcher(
        session_factory=session_factory,
        provider=app.state.commentary_provider,
        broadcaster=broadcaster,
    )
    commentary_dispatcher.bind_loop(running_loop)
    app.state.commentary_dispatcher = commentary_dispatcher

    if settings.app_env in ("development", "test"):
        # Ensure tables exist during quick local dev startup.
        # In production, schema changes are applied via Alembic migrations.
        Base.metadata.create_all(bind=db_engine)

    with session_factory() as db:
        seed_admin_user(db, settings)
        seed_demo_match(db, match_id=settings.demo_match_id)

    def _publish_ball(ball: Ball, _match: Match) -> None:
        broadcaster.publish(ball.match_id, build_ball_event(ball))
        commentary_dispatcher.schedule(ball.match_id, ball.seq)

    simulator_worker: SimulatorWorker | None = None
    if settings.simulator_enabled and settings.app_env != "test":
        simulator_worker = SimulatorWorker(
            session_factory=session_factory,
            engine=db_engine,
            database_url=settings.database_url,
            match_id=settings.demo_match_id,
            interval_seconds=settings.simulator_interval_seconds,
            lease_seconds=settings.simulator_lease_seconds,
            demo_match_id=settings.demo_match_id,
            on_ball_committed=_publish_ball,
        )
        simulator_worker.start()
    app.state.simulator_worker = simulator_worker

    logger.info("KrikBuzz Live backend started (env=%s).", settings.app_env)
    try:
        yield
    finally:
        if simulator_worker is not None:
            await simulator_worker.stop()
        await commentary_dispatcher.shutdown()


def create_app(
    *,
    settings_override=None,
    session_factory_override=None,
    engine_override=None,
    broadcaster_override: RealtimeBroadcaster | None = None,
    moderation_provider_override: ChatModerationProvider | None = None,
    commentary_provider_override: CommentaryProvider | None = None,
    ask_provider_override: AskMatchProvider | None = None,
) -> FastAPI:
    settings = settings_override or get_settings()

    if settings.chat_moderation_fail_mode == "local_only":
        logger.warning(
            "CHAT_MODERATION_FAIL_MODE='local_only' is active (development/test only). "
            "Do not use this mode in production."
        )

    app = FastAPI(
        title="KrikBuzz Live API",
        version="0.6.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.session_factory = session_factory_override
    app.state.engine = engine_override
    app.state.broadcaster = broadcaster_override or InMemoryBroadcaster(
        max_queue_size=settings.ws_client_queue_size
    )
    app.state.moderation_provider = (
        moderation_provider_override
        or GeminiChatModerationProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.gemini_timeout_seconds,
        )
    )
    app.state.commentary_provider = (
        commentary_provider_override
        or GeminiCommentaryProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.gemini_timeout_seconds,
        )
    )
    app.state.ask_provider = (
        ask_provider_override
        or GeminiAskMatchProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.gemini_timeout_seconds,
        )
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def _add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )
        return response

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error."},
        )

    app.include_router(health_router, prefix="/api")
    app.include_router(auth_router, prefix="/api")
    app.include_router(matches_router, prefix="/api")
    app.include_router(predictions_router, prefix="/api")
    app.include_router(chat_router, prefix="/api")
    app.include_router(commentary_router, prefix="/api")
    app.include_router(ask_router, prefix="/api")
    app.include_router(websocket_router)

    return app


app = create_app()
