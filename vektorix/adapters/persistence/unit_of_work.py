"""SQLite Unit of Work — one atomic transaction boundary, single-writer (PER-4/5).

A Unit of Work opens ``BEGIN IMMEDIATE`` on entry and exposes a snapshot store and
an event outbox that both write inside that one transaction. ``commit`` flushes
state + events together (co-commit, RR-1); any exit without an explicit commit —
including an exception — rolls everything back (no partial transition).

Single-writer is enforced by a process-level lock acquired for the duration of the
transaction. The MVP runs one connection in one process, so a single connection
lock IS the single-writer guarantee (VEK-7 DP-1); ``writer_key`` is carried for the
future per-Account isolation that a Postgres advisory lock / per-account connection
will provide (ADR-008). Nesting a Unit of Work is not supported (one connection,
one live transaction).
"""

from __future__ import annotations

import sqlite3
import threading
from types import TracebackType

from vektorix.ports.persistence import PersistenceError

from .outbox import SqliteEventOutbox
from .snapshot_store import SqliteSnapshotStore


class SqliteUnitOfWork:
    """A transaction-scoped Unit of Work over one sqlite3 connection."""

    def __init__(self, conn: sqlite3.Connection, lock: threading.Lock) -> None:
        self._conn = conn
        self._lock = lock
        self._active = False
        self._committed = False
        # Bound on enter; declared here so the attributes always exist.
        self.snapshots: SqliteSnapshotStore
        self.events: SqliteEventOutbox

    def __enter__(self) -> SqliteUnitOfWork:
        self._lock.acquire()
        try:
            self._conn.execute("BEGIN IMMEDIATE")
        except BaseException:
            self._lock.release()
            raise
        self._active = True
        self._committed = False
        self.snapshots = SqliteSnapshotStore(self._conn)
        self.events = SqliteEventOutbox(self._conn)
        return self

    def commit(self) -> None:
        if not self._active:
            raise PersistenceError("commit() called outside an active transaction")
        self._conn.execute("COMMIT")
        self._active = False
        self._committed = True

    def rollback(self) -> None:
        if self._active:
            self._conn.execute("ROLLBACK")
            self._active = False

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            if self._active:
                self._conn.execute("ROLLBACK")
                self._active = False
        finally:
            self._lock.release()


class SqliteUnitOfWorkFactory:
    """Begins single-writer Units of Work over one shared connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        # One connection ⇒ one live transaction ⇒ a single lock is the writer guard.
        self._lock = threading.Lock()

    def begin(self, writer_key: str = "default") -> SqliteUnitOfWork:
        # writer_key is reserved for future per-Account isolation (ADR-008); on the
        # MVP single connection all writers serialize on the same lock.
        return SqliteUnitOfWork(self._conn, self._lock)
