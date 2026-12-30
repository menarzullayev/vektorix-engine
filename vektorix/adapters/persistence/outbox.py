"""Transactional outbox (ADR-008 PER-3, RR-1).

Domain events are appended to the ``outbox`` table in the SAME transaction as the
state change (co-commit), then relayed at-least-once to Monitoring. The outbox is
audit/integration only — it is NEVER read to reconstruct an aggregate (that would
be event sourcing, forbidden by ADR-003). The relay side reads unrelayed rows and
marks them relayed; a crash between commit and relay simply leaves them unrelayed
(at-least-once, never lost).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import datetime

from vektorix.core.shared_kernel import (
    CorrelationId,
    DomainEvent,
    DomainEventType,
    EventId,
    Timestamp,
)

from .serialization import from_json, to_json


def _row_to_event(row: sqlite3.Row) -> DomainEvent:
    correlation = row["correlation_id"]
    return DomainEvent(
        event_id=EventId(row["event_id"]),
        event_type=DomainEventType(row["event_type"]),
        occurred_at=Timestamp(datetime.fromisoformat(row["occurred_at"])),
        payload=from_json(row["payload"]),
        correlation_id=None if correlation is None else CorrelationId(correlation),
    )


class SqliteEventOutbox:
    """Write side: append events for co-commit (transaction-scoped)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(self, event: DomainEvent) -> None:
        self._conn.execute(
            "INSERT INTO outbox (event_id, event_type, occurred_at, correlation_id, payload) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                event.event_id,
                event.event_type.value,
                event.occurred_at.value.isoformat(),
                event.correlation_id,
                to_json(dict(event.payload)),
            ),
        )


class SqliteOutboxRelay:
    """Read side: drain unrelayed events and mark them relayed (own transaction)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def unrelayed(self, limit: int = 100) -> Sequence[DomainEvent]:
        rows = self._conn.execute(
            "SELECT event_id, event_type, occurred_at, correlation_id, payload "
            "FROM outbox WHERE relayed_at IS NULL ORDER BY seq LIMIT ?",
            (limit,),
        ).fetchall()
        return [_row_to_event(row) for row in rows]

    def mark_relayed(self, event_ids: Sequence[str]) -> None:
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            self._conn.executemany(
                "UPDATE outbox SET relayed_at = datetime('now') "
                "WHERE event_id = ? AND relayed_at IS NULL",
                [(eid,) for eid in event_ids],
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
