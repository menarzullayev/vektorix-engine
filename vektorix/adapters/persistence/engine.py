"""SQLite engine factory (ADR-008 MVP substrate).

Durability-first PRAGMAs: WAL journal + ``synchronous=FULL`` so a committed
transaction survives a crash/power-loss (the write-ahead durability the
OrderIntent and Drawdown-HWM invariants depend on — PER-1/ADR-006). Foreign keys
are enforced; a busy timeout avoids spurious "database is locked" under the
single-writer lock.

Transactions are managed explicitly by the Unit of Work (``isolation_level=None``
= autocommit off at the driver level; we issue ``BEGIN IMMEDIATE`` / ``COMMIT``
ourselves), so transaction boundaries are precise and a forgotten commit cannot
silently persist.

The interface is intentionally a thin ``sqlite3.Connection`` so a Postgres
adapter can be swapped in later (ADR-008) behind the same Unit of Work / store
ports.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

#: Wait up to 5s for the write lock before raising "database is locked".
_BUSY_TIMEOUT_MS = 5000


def create_connection(database: str | Path) -> sqlite3.Connection:
    """Open a durability-configured SQLite connection.

    ``database`` may be a file path or ``":memory:"``. WAL requires a real file;
    in-memory is intended only for throwaway unit checks that do not assert WAL.
    """
    conn = sqlite3.connect(
        str(database),
        isolation_level=None,  # explicit BEGIN/COMMIT — precise tx boundaries
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    is_file = str(database) != ":memory:"
    if is_file:
        conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS}")
    return conn


def journal_mode(conn: sqlite3.Connection) -> str:
    """Return the active journal mode (``wal`` for a configured file DB)."""
    row = conn.execute("PRAGMA journal_mode").fetchone()
    return str(row[0]).lower()
