"""Deploys don't take the API down: startup migrations never queue requests behind a lock.

The app migrates its own schema when it starts. In a rolling deploy the new
version starts while the old one is still serving, often with a slow query (a
report, a backup) holding an ordinary read lock on a table. An ALTER TABLE then
waits for that lock, and every request that touches the table queues behind the
ALTER: a restart becomes an outage.
"""

from __future__ import annotations

import threading
import time

import pytest
from sqlalchemy import Engine, text

from app.config import Settings
from app.db import MIGRATIONS, init_db, pending_migrations


def _slow_query_holds(engine: Engine, table: str):
    """A transaction that has read `table` and stays open, like a long report."""
    conn = engine.connect()
    conn.execute(text(f"SELECT count(*) FROM {table}"))  # noqa: S608 (fixed table names)
    return conn


def _request_time(engine: Engine, table: str, timeout_ms: int = 3000) -> float:
    """How long an ordinary read of `table` takes; inf if it had to wait out timeout_ms."""
    started = time.monotonic()
    with engine.connect() as conn:
        conn.execute(text(f"SET LOCAL statement_timeout = {timeout_ms}"))
        try:
            conn.execute(text(f"SELECT id FROM {table} LIMIT 1"))  # noqa: S608
        except Exception:  # noqa: BLE001 - canceled by statement_timeout
            return float("inf")
        finally:
            conn.rollback()
    return time.monotonic() - started


def _restart(engine: Engine, settings: Settings) -> None:
    init_db(
        engine,
        with_seat_index=not settings.has("missing_index"),
        every_start=settings.has("migrations_every_start"),
    )


@pytest.mark.catches_migrations_every_start
@pytest.mark.parametrize("table", ["orders", "seats", "users"])
def test_a_restart_during_a_slow_query_doesnt_block_requests(
    engine: Engine, settings: Settings, table: str
) -> None:
    slow = _slow_query_holds(engine, table)
    restart = threading.Thread(target=_restart, args=(engine, settings), daemon=True)
    try:
        restart.start()
        time.sleep(0.5)  # the new version is now migrating
        waited = _request_time(engine, table)
    finally:
        slow.rollback()
        slow.close()
        restart.join(timeout=30)
    assert waited < 1.0, f"a read of {table} waited {waited:.1f}s behind the restart's migrations"


def test_every_migration_has_run_once_and_a_restart_runs_none(
    engine: Engine, settings: Settings
) -> None:
    assert pending_migrations(engine) == []
    with engine.connect() as conn:
        recorded = list(
            conn.scalars(text("SELECT name FROM schema_migrations ORDER BY applied_at, name"))
        )
    assert sorted(recorded) == sorted(name for name, _ in MIGRATIONS)


def test_a_new_migration_that_cant_get_its_lock_fails_fast(
    engine: Engine, settings: Settings
) -> None:
    """While a slow query holds the table, a pending migration gives up in about 2 s
    instead of queueing every request behind it, and runs on the next start."""
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM schema_migrations WHERE name = 'payments'"))
    slow = _slow_query_holds(engine, "orders")
    failed: list[BaseException] = []

    def start() -> None:
        try:
            init_db(engine, with_seat_index=not settings.has("missing_index"))
        except Exception as exc:  # noqa: BLE001
            failed.append(exc)

    began = time.monotonic()
    restart = threading.Thread(target=start, daemon=True)
    try:
        restart.start()
        time.sleep(0.3)
        waited = _request_time(engine, "orders")
        restart.join(timeout=10)
    finally:
        slow.rollback()
        slow.close()
    assert failed and "lock timeout" in str(failed[0]), failed
    assert time.monotonic() - began < 5
    assert waited < 3.0, f"a read of orders waited {waited:.1f}s behind the pending migration"
    # The next start, with the table free, runs it.
    init_db(engine, with_seat_index=not settings.has("missing_index"))
    assert pending_migrations(engine) == []
