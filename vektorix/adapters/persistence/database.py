"""Database facade — wires engine + migrations + Unit-of-Work + outbox relay.

The single composition point for the persistence substrate. ``open`` creates a
durability-configured connection and migrates it to the latest schema; the
returned :class:`Database` hands out single-writer Units of Work and an outbox
relay. Recovery is intentionally trivial (ADR-008): there is no event replay —
durable snapshots are simply read back, and any events left unrelayed by a crash
are still in the outbox.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .engine import create_connection
from .outbox import SqliteOutboxRelay
from .schema import current_version, migrate_up
from .unit_of_work import SqliteUnitOfWorkFactory


class Database:
    """Owns the connection and exposes the persistence ports."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._uow_factory = SqliteUnitOfWorkFactory(conn)

    @classmethod
    def open(cls, database: str | Path, *, migrate: bool = True) -> Database:
        conn = create_connection(database)
        if migrate:
            migrate_up(conn)
        return cls(conn)

    @property
    def schema_version(self) -> int:
        return current_version(self._conn)

    def unit_of_work_factory(self) -> SqliteUnitOfWorkFactory:
        return self._uow_factory

    def outbox_relay(self) -> SqliteOutboxRelay:
        return SqliteOutboxRelay(self._conn)

    def close(self) -> None:
        self._conn.close()
