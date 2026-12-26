from __future__ import annotations

from fastapi import APIRouter, WebSocket

from app.database.session import SessionLocal
from app.websocket.handler import handle_match_websocket

router = APIRouter(tags=["websocket"])


@router.websocket("/ws")
async def match_websocket(websocket: WebSocket) -> None:
    """Real-time match feed at `/ws?matchId={id}&since={seq}`."""
    app_state = websocket.app.state
    settings = app_state.settings
    session_factory = app_state.session_factory or SessionLocal
    broadcaster = app_state.broadcaster
    replay_hook = getattr(app_state, "ws_after_replay_batch_hook", None)

    await handle_match_websocket(
        websocket,
        match_id=websocket.query_params.get("matchId"),
        raw_since=websocket.query_params.get("since"),
        session_factory=session_factory,
        broadcaster=broadcaster,
        replay_batch_size=settings.ws_replay_batch_size,
        after_replay_batch_hook=replay_hook,
    )
