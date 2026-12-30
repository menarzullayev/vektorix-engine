"""Schema migrations — forward + reversible (ADR-008, VEK-7 MG-1..5).

Every migration ships an ``up`` and a ``down`` (expand→contract discipline, so a
rollback to a prior process can still read the schema — VEK-7 BD-F4). The runner
records applied versions in ``schema_migrations`` and supports ``migrate_up`` /
``migrate_down`` / ``current_version``; the CI/arch suite proves up→down→up
reversibility.

The base schema is two tables:

* ``aggregate_snapshot`` — state-based current state per aggregate (no event log).
* ``outbox`` — transactional outbox of domain events (audit/integration only,
  never replayed into an aggregate).

Concrete per-aggregate tables (account, order_intent, …) are introduced by their
own phases (P3+) as additive migrations.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    up: str
    down: str


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        name="initial_substrate",
        up="""
        CREATE TABLE aggregate_snapshot (
            aggregate_type TEXT    NOT NULL,
            aggregate_id   TEXT    NOT NULL,
            version        INTEGER NOT NULL,
            state          TEXT    NOT NULL,
            updated_at     TEXT    NOT NULL,
            PRIMARY KEY (aggregate_type, aggregate_id)
        );
        CREATE TABLE outbox (
            seq            INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id       TEXT    NOT NULL UNIQUE,
            event_type     TEXT    NOT NULL,
            occurred_at    TEXT    NOT NULL,
            correlation_id TEXT,
            payload        TEXT    NOT NULL,
            relayed_at     TEXT
        );
        CREATE INDEX idx_outbox_unrelayed ON outbox (seq) WHERE relayed_at IS NULL;
        """,
        down="""
        DROP INDEX IF EXISTS idx_outbox_unrelayed;
        DROP TABLE IF EXISTS outbox;
        DROP TABLE IF EXISTS aggregate_snapshot;
        """,
    ),
)


def _statements(script: str) -> list[str]:
    """Split a DDL script into individual statements (no internal semicolons)."""
    return [stmt.strip() for stmt in script.split(";") if stmt.strip()]


def _ensure_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version    INTEGER PRIMARY KEY,
            name       TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )


def current_version(conn: sqlite3.Connection) -> int:
    _ensure_migrations_table(conn)
    row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def migrate_up(conn: sqlite3.Connection, target: int | None = None) -> int:
    """Apply pending migrations up to ``target`` (or the latest). Returns version."""
    _ensure_migrations_table(conn)
    at = current_version(conn)
    ceiling = MIGRATIONS[-1].version if target is None else target
    for migration in MIGRATIONS:
        if at < migration.version <= ceiling:
            conn.execute("BEGIN IMMEDIATE")
            try:
                for stmt in _statements(migration.up):
                    conn.execute(stmt)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) "
                    "VALUES (?, ?, datetime('now'))",
                    (migration.version, migration.name),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            at = migration.version
    return at


def migrate_down(conn: sqlite3.Connection, target: int) -> int:
    """Reverse migrations down to ``target`` (exclusive of target). Returns version."""
    _ensure_migrations_table(conn)
    at = current_version(conn)
    for migration in reversed(MIGRATIONS):
        if target < migration.version <= at:
            conn.execute("BEGIN IMMEDIATE")
            try:
                for stmt in _statements(migration.down):
                    conn.execute(stmt)
                conn.execute(
                    "DELETE FROM schema_migrations WHERE version = ?", (migration.version,)
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
    return current_version(conn)
