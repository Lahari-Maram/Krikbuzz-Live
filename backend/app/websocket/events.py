from __future__ import annotations

from typing import Any

from app.models.ball import Ball
from app.schemas.match import BallResponse


def build_ball_event(ball: Ball) -> dict[str, Any]:
    """Build the canonical WebSocket payload for a committed delivery.

    Always includes `type="ball"`, top-level monotonic `seq`, and complete
    persisted ball fields inside `ball`.
    """
    ball_data = BallResponse.model_validate(ball).model_dump(mode="json")
    return {
        "type": "ball",
        "seq": ball.seq,
        "ball": ball_data,
    }
