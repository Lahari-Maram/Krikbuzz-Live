#!/bin/sh
set -eu

# 1. Apply PostgreSQL/SQLite Alembic migrations cleanly before serving traffic.
alembic upgrade head

# 2. Run single Uvicorn worker so InMemoryBroadcaster shares all WebSocket clients.
#    Do NOT increase --workers above 1 until Redis Pub/Sub is implemented (Phase 9).
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
