from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class Subscription:
    """Per-client bounded queue subscription for a single match stream."""

    def __init__(self, match_id: str, max_queue_size: int = 128) -> None:
        self.match_id = match_id
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=max_queue_size)
        self.overflowed = False
        self.overflow_event = asyncio.Event()

    def enqueue_nowait(self, event: dict[str, Any]) -> bool:
        """Enqueue an event without blocking.

        Never silently drops data: on QueueFull, flags `overflowed=True` and sets
        `overflow_event` so the WebSocket handler catches up from persistent DB storage.
        """
        try:
            self.queue.put_nowait(event)
            return True
        except asyncio.QueueFull:
            self.overflowed = True
            self.overflow_event.set()
            return False

    def clear_overflow(self) -> None:
        self.overflowed = False
        self.overflow_event.clear()

    def drain_nowait(self) -> list[dict[str, Any]]:
        """Pop all currently buffered events without waiting."""
        items: list[dict[str, Any]] = []
        while True:
            try:
                items.append(self.queue.get_nowait())
            except asyncio.QueueEmpty:
                break
        return items


class RealtimeBroadcaster(Protocol):
    """Protocol abstracting fan-out so Redis Pub/Sub can replace InMemoryBroadcaster later."""

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None: ...

    def subscribe(self, match_id: str) -> Subscription: ...

    def unsubscribe(self, subscription: Subscription) -> None: ...

    def publish(self, match_id: str, event: dict[str, Any]) -> None: ...

    def subscriber_count(self, match_id: str | None = None) -> int: ...


class InMemoryBroadcaster:
    """Thread-safe single-instance match-scoped broadcaster using bounded per-client queues.

    Safe to call `publish()` from sync worker threads (`asyncio.to_thread` or Starlette
    threadpool routes) via `loop.call_soon_threadsafe`.
    """

    def __init__(self, max_queue_size: int = 128) -> None:
        self.max_queue_size = max_queue_size
        self._lock = threading.Lock()
        self._subscribers: dict[str, set[Subscription]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            self._loop = loop

    def subscribe(self, match_id: str) -> Subscription:
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None

        sub = Subscription(match_id=match_id, max_queue_size=self.max_queue_size)
        with self._lock:
            if running_loop is not None:
                self._loop = running_loop
            self._subscribers.setdefault(match_id, set()).add(sub)
        return sub

    def unsubscribe(self, subscription: Subscription) -> None:
        with self._lock:
            subs = self._subscribers.get(subscription.match_id)
            if subs is None:
                return
            subs.discard(subscription)
            if not subs:
                del self._subscribers[subscription.match_id]

    def subscriber_count(self, match_id: str | None = None) -> int:
        with self._lock:
            if match_id is not None:
                return len(self._subscribers.get(match_id, ()))
            return sum(len(subs) for subs in self._subscribers.values())

    def _deliver_sync(self, match_id: str, event: dict[str, Any]) -> None:
        """Enqueue event on the loop thread to all subscribers of `match_id` only."""
        with self._lock:
            targets = list(self._subscribers.get(match_id, ()))

        for sub in targets:
            accepted = sub.enqueue_nowait(event)
            if not accepted:
                logger.warning(
                    "WebSocket queue overflow for match '%s'; flagging DB catch-up.",
                    match_id,
                )

    def publish(self, match_id: str, event: dict[str, Any]) -> None:
        """Publish an already-committed event to subscribers of `match_id`."""
        with self._lock:
            loop = self._loop

        if loop is None or loop.is_closed():
            # No active event loop bound yet (e.g., direct unit tests without WS server).
            return

        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None

        if current_loop is loop:
            self._deliver_sync(match_id, event)
        else:
            loop.call_soon_threadsafe(self._deliver_sync, match_id, event)
