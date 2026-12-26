from __future__ import annotations

import asyncio
import logging

from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.simulator.locking import SimulatorLeaseGuard, get_in_process_lock
from app.simulator.service import (
    LeaseLostError,
    MatchNotFoundError,
    OnBallCommittedCallback,
    generate_and_commit_ball,
)

logger = logging.getLogger(__name__)


class SimulatorWorker:
    """Background worker that continuously generates deliveries for a single match."""

    def __init__(
        self,
        session_factory: sessionmaker,
        engine: Engine,
        database_url: str,
        match_id: str,
        *,
        interval_seconds: float = 3.0,
        lease_seconds: int = 15,
        demo_match_id: str = "demo",
        on_ball_committed: OnBallCommittedCallback | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.engine = engine
        self.database_url = database_url
        self.match_id = match_id
        self.interval_seconds = interval_seconds
        self.demo_match_id = demo_match_id
        self.on_ball_committed = on_ball_committed
        self.lease_guard = SimulatorLeaseGuard(
            session_factory=session_factory,
            engine=engine,
            match_id=match_id,
            lease_seconds=lease_seconds,
        )
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            logger.warning("SimulatorWorker for '%s' is already running.", self.match_id)
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name=f"sim-{self.match_id}")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._task.cancel()
            finally:
                self._task = None
        self.lease_guard.release()

    async def _run_loop(self) -> None:
        in_process_lock = get_in_process_lock(self.database_url, self.match_id)
        logger.info(
            "Starting simulator worker %s for match '%s' (interval=%.2fs).",
            self.lease_guard.owner_id,
            self.match_id,
            self.interval_seconds,
        )
        while not self._stop_event.is_set():
            try:
                async with in_process_lock:
                    acquired = await asyncio.to_thread(self.lease_guard.try_acquire_or_renew)
                    if not acquired:
                        logger.debug(
                            "Match '%s' simulator lease held by another worker; waiting.",
                            self.match_id,
                        )
                    else:
                        await asyncio.to_thread(self._tick_once)
            except LeaseLostError:
                logger.warning(
                    "Simulator lease lost for match '%s'; will retry acquisition.",
                    self.match_id,
                )
            except MatchNotFoundError:
                logger.warning(
                    "Match '%s' not found; simulator waiting for seed.",
                    self.match_id,
                )
            except Exception:
                logger.exception(
                    "Unexpected error in simulator loop for match '%s'.",
                    self.match_id,
                )

            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self.interval_seconds,
                )
            except asyncio.TimeoutError:
                continue

    def _tick_once(self) -> None:
        with self.session_factory() as db:
            ball, _match = generate_and_commit_ball(
                db,
                self.match_id,
                lease_guard=self.lease_guard,
                demo_match_id=self.demo_match_id,
                on_ball_committed=self.on_ball_committed,
            )
            logger.debug(
                "Committed ball seq=%d for match '%s' (%d.%d).",
                ball.seq,
                self.match_id,
                ball.over_number - 1,
                ball.ball_in_over,
            )
