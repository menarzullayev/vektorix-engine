"""SQLite state-snapshot store with optimistic concurrency (ADR-008, RR-3/RR-4).

Stores one current-state row per aggregate. A write must declare the version it
read; if the stored version has since moved, the write raises
:class:`ConcurrencyError` instead of clobbering — this, with single-writer Units
of Work, gives duplicate/stale-command protection. State is never rebuilt from
events (no event sourcing).

This store operates on the connection WITHIN the Unit of Work's transaction; it
never issues BEGIN/COMMIT itself.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from vektorix.ports.persistence import AggregateState, ConcurrencyError, Snapshot

from .serialization import from_json, to_json


class SqliteSnapshotStore:
    """SnapshotStore over a single sqlite3 connection (transaction-scoped)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def load(self, aggregate_type: str, aggregate_id: str) -> Snapshot | None:
        row = self._conn.execute(
            "SELECT version, state FROM aggregate_snapshot "
            "WHERE aggregate_type = ? AND aggregate_id = ?",
            (aggregate_type, aggregate_id),
        ).fetchone()
        if row is None:
            return None
        state: AggregateState = from_json(row["state"])
        return Snapshot(aggregate_type, aggregate_id, int(row["version"]), state)

    def save(
        self,
        aggregate_type: str,
        aggregate_id: str,
        state: AggregateState,
        expected_version: int,
    ) -> int:
        if expected_version < 0:
            raise ValueError("expected_version must be >= 0")
        new_version = expected_version + 1
        payload = to_json(dict(state))
        if expected_version == 0:
            try:
                self._conn.execute(
                    "INSERT INTO aggregate_snapshot "
                    "(aggregate_type, aggregate_id, version, state, updated_at) "
                    "VALUES (?, ?, ?, ?, datetime('now'))",
                    (aggregate_type, aggregate_id, new_version, payload),
                )
            except sqlite3.IntegrityError as exc:
                raise ConcurrencyError(
                    f"{aggregate_type}:{aggregate_id} already exists "
                    "(expected_version=0 means insert)"
                ) from exc
        else:
            cur = self._conn.execute(
                "UPDATE aggregate_snapshot "
                "SET version = ?, state = ?, updated_at = datetime('now') "
                "WHERE aggregate_type = ? AND aggregate_id = ? AND version = ?",
                (new_version, payload, aggregate_type, aggregate_id, expected_version),
            )
            if cur.rowcount == 0:
                raise ConcurrencyError(
                    f"{aggregate_type}:{aggregate_id} version moved from "
                    f"{expected_version} (stale/concurrent write rejected)"
                )
        return new_version

    def all(self, aggregate_type: str) -> Sequence[Snapshot]:
        rows = self._conn.execute(
            "SELECT aggregate_id, version, state FROM aggregate_snapshot "
            "WHERE aggregate_type = ? ORDER BY aggregate_id",
            (aggregate_type,),
        ).fetchall()
        return [
            Snapshot(
                aggregate_type, row["aggregate_id"], int(row["version"]), from_json(row["state"])
            )
            for row in rows
        ]
