"""Relational persistence substrate (ADR-008): SQLite WAL today, Postgres-ready.

State-snapshot store (no event sourcing) + transactional outbox + single-writer
Unit of Work + reversible migrations. Implements the ports in
``vektorix.ports.persistence``.
"""

from __future__ import annotations

from .database import Database
from .engine import create_connection, journal_mode
from .outbox import SqliteEventOutbox, SqliteOutboxRelay
from .schema import MIGRATIONS, current_version, migrate_down, migrate_up
from .serialization import from_json, to_json
from .snapshot_store import SqliteSnapshotStore
from .unit_of_work import SqliteUnitOfWork, SqliteUnitOfWorkFactory

__all__ = [
    "MIGRATIONS",
    "Database",
    "SqliteEventOutbox",
    "SqliteOutboxRelay",
    "SqliteSnapshotStore",
    "SqliteUnitOfWork",
    "SqliteUnitOfWorkFactory",
    "create_connection",
    "current_version",
    "from_json",
    "journal_mode",
    "migrate_down",
    "migrate_up",
    "to_json",
]
