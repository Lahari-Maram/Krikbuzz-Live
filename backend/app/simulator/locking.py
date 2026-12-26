from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import Connection, Engine, delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

from app.models.simulator_lease import SimulatorLease

logger = logging.getLogger(__name__)

# In-process lock registry to serialize coroutine ticks per (database, match_id).
_IN_PROCESS_LOCKS: dict[tuple[str, str], asyncio.Lock] = {}


def get_in_process_lock(database_url: str, match_id: str) -> asyncio.Lock:
    key = (database_url, match_id)
    lock = _IN_PROCESS_LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _IN_PROCESS_LOCKS[key] = lock
    return lock


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_advisory_lock_id(match_id: str) -> int:
    """Compute a deterministic signed 64-bit integer for pg_try_advisory_lock."""
    digest = hashlib.blake2b(f"krikbuzz-sim:{match_id}".encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


class SimulatorLeaseGuard:
    """Acquires, renews, verifies, and releases a single-worker lock for a match.

    Strategy:
    - PostgreSQL: session-level `pg_try_advisory_lock` on a dedicated connection
      (auto-released by Postgres on process death) + `simulator_leases` upsert for visibility.
    - SQLite: atomic `INSERT ... ON CONFLICT ... DO UPDATE ... WHERE` lease row
      (executed as one write-locked statement) + in-process `asyncio.Lock`.
    """

    def __init__(
        self,
        session_factory: sessionmaker,
        engine: Engine,
        match_id: str,
        *,
        lease_seconds: int = 15,
        owner_id: str | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.engine = engine
        self.match_id = match_id
        self.lease_seconds = lease_seconds
        self.owner_id = owner_id or f"sim-{uuid.uuid4().hex[:12]}"
        self._dialect = engine.dialect.name
        self._pg_conn: Connection | None = None
        self._pg_lock_id = compute_advisory_lock_id(match_id)

    @property
    def is_postgres(self) -> bool:
        return self._dialect == "postgresql"

    def try_acquire_or_renew(self, now: datetime | None = None) -> bool:
        """Atomically acquire the lease if free/expired, or renew if owned by us."""
        current = now or datetime.now(timezone.utc)
        expires_at = current + timedelta(seconds=self.lease_seconds)

        if self.is_postgres and self._pg_conn is None:
            conn = self.engine.connect()
            try:
                acquired = bool(
                    conn.execute(
                        text("SELECT pg_try_advisory_lock(:lock_id)"),
                        {"lock_id": self._pg_lock_id},
                    ).scalar_one()
                )
            except Exception:
                conn.close()
                raise
            if not acquired:
                conn.close()
                return False
            self._pg_conn = conn

        with self.session_factory() as db:
            insert_fn = pg_insert if self.is_postgres else sqlite_insert
            table = SimulatorLease.__table__
            stmt = insert_fn(table).values(
                match_id=self.match_id,
                owner_id=self.owner_id,
                heartbeat_at=current,
                expires_at=expires_at,
            )
            upsert_stmt = stmt.on_conflict_do_update(
                index_elements=[table.c.match_id],
                set_={
                    "owner_id": stmt.excluded.owner_id,
                    "heartbeat_at": stmt.excluded.heartbeat_at,
                    "expires_at": stmt.excluded.expires_at,
                },
                where=(
                    (table.c.owner_id == self.owner_id)
                    | (table.c.expires_at <= current)
                ),
            )
            db.execute(upsert_stmt)
            db.commit()

            holder = db.execute(
                select(SimulatorLease.owner_id).where(
                    SimulatorLease.match_id == self.match_id
                )
            ).scalar_one_or_none()

        won = holder == self.owner_id
        if not won and self.is_postgres and self._pg_conn is not None:
            self._release_pg_advisory_lock()
        return won

    def is_owned_in_session(self, db: Session, now: datetime | None = None) -> bool:
        """Verify inside an active DB transaction that this worker still holds a live lease."""
        current = now or datetime.now(timezone.utc)
        lease = db.get(SimulatorLease, self.match_id)
        if lease is None:
            return False
        return lease.owner_id == self.owner_id and _as_utc(lease.expires_at) > current

    def _release_pg_advisory_lock(self) -> None:
        if self._pg_conn is None:
            return
        try:
            self._pg_conn.execute(
                text("SELECT pg_advisory_unlock(:lock_id)"),
                {"lock_id": self._pg_lock_id},
            )
        except Exception as exc:
            logger.warning("Failed to release PostgreSQL advisory lock: %s", exc)
        finally:
            try:
                self._pg_conn.close()
            finally:
                self._pg_conn = None

    def release(self) -> None:
        """Release the lease row (only if we still own it) and any PG advisory lock."""
        try:
            with self.session_factory() as db:
                db.execute(
                    delete(SimulatorLease).where(
                        SimulatorLease.match_id == self.match_id,
                        SimulatorLease.owner_id == self.owner_id,
                    )
                )
                db.commit()
        except Exception as exc:
            logger.warning("Failed to release simulator lease row: %s", exc)
        finally:
            self._release_pg_advisory_lock()
