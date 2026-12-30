"""Unit tests for the P2 persistence substrate (ADR-008)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from vektorix.adapters.persistence import (
    Database,
    create_connection,
    current_version,
    from_json,
    journal_mode,
    migrate_down,
    migrate_up,
    to_json,
)
from vektorix.core.shared_kernel import DomainEvent, DomainEventType, EventId, Timestamp
from vektorix.ports.persistence import (
    ConcurrencyError,
    EventOutbox,
    SnapshotStore,
    UnitOfWork,
)

_PROBE_EVENT = DomainEvent(
    event_id=EventId("probe-1"),
    event_type=DomainEventType.SIGNAL_GENERATED,
    occurred_at=Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC)),
)


@pytest.fixture
def db(tmp_path: Path) -> Database:
    return Database.open(tmp_path / "vektorix.sqlite")


# ── serialization codec (Decimal / datetime round-trip) ──────────────────────
def test_serialization_roundtrips_decimal_and_datetime() -> None:
    original = {
        "balance": Decimal("3000.55"),
        "opened_at": datetime(2026, 6, 20, 12, 0, tzinfo=UTC),
        "symbol": "XAUUSD",
        "count": 3,
        "live": True,
        "note": None,
        "nested": {"pnl": Decimal("-12.30")},
    }
    restored = from_json(to_json(original))
    assert restored == original
    assert isinstance(restored["balance"], Decimal)
    assert restored["nested"]["pnl"] == Decimal("-12.30")


def test_serialization_rejects_nonfinite_and_naive() -> None:
    with pytest.raises(ValueError):
        to_json({"x": Decimal("NaN")})
    with pytest.raises(ValueError):
        to_json({"x": datetime(2026, 1, 1)})  # naive


# ── engine durability pragmas ────────────────────────────────────────────────
def test_engine_durability_pragmas(tmp_path: Path) -> None:
    conn = create_connection(tmp_path / "d.sqlite")
    assert journal_mode(conn) == "wal"
    assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2  # FULL
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


# ── migrations (forward + reversible) ────────────────────────────────────────
def test_migrations_apply_and_record_version(tmp_path: Path) -> None:
    conn = create_connection(tmp_path / "m.sqlite")
    assert current_version(conn) == 0
    v = migrate_up(conn)
    assert v == 1
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"aggregate_snapshot", "outbox"} <= tables


def test_migrations_are_reversible(tmp_path: Path) -> None:
    conn = create_connection(tmp_path / "r.sqlite")
    top = migrate_up(conn)
    assert migrate_down(conn, 0) == 0
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "aggregate_snapshot" not in tables
    assert migrate_up(conn) == top  # up → down → up restores


# ── snapshot store (optimistic version) ──────────────────────────────────────
def test_snapshot_save_and_load(db: Database) -> None:
    f = db.unit_of_work_factory()
    with f.begin("acct-1") as uow:
        v = uow.snapshots.save("Account", "acct-1", {"balance": Decimal("100.50")}, 0)
        assert v == 1
        uow.commit()
    with f.begin("acct-1") as uow:
        snap = uow.snapshots.load("Account", "acct-1")
    assert snap is not None
    assert snap.version == 1
    assert snap.state["balance"] == Decimal("100.50")


def test_snapshot_optimistic_version_increments(db: Database) -> None:
    f = db.unit_of_work_factory()
    with f.begin() as uow:
        uow.snapshots.save("Account", "a", {"x": 1}, 0)
        uow.commit()
    with f.begin() as uow:
        v = uow.snapshots.save("Account", "a", {"x": 2}, 1)
        assert v == 2
        uow.commit()


def test_snapshot_stale_write_raises(db: Database) -> None:
    f = db.unit_of_work_factory()
    with f.begin() as uow:
        uow.snapshots.save("Account", "a", {"x": 1}, 0)
        uow.commit()
    with f.begin() as uow:
        uow.snapshots.save("Account", "a", {"x": 2}, 1)
        uow.commit()
    with f.begin() as uow:
        with pytest.raises(ConcurrencyError):
            uow.snapshots.save("Account", "a", {"x": 3}, 1)  # stale: now at v2
        uow.rollback()


def test_snapshot_double_insert_raises(db: Database) -> None:
    f = db.unit_of_work_factory()
    with f.begin() as uow:
        uow.snapshots.save("Account", "a", {"x": 1}, 0)
        uow.commit()
    with f.begin() as uow:
        with pytest.raises(ConcurrencyError):
            uow.snapshots.save("Account", "a", {"x": 9}, 0)  # already exists
        uow.rollback()


# ── unit of work commit / rollback semantics ─────────────────────────────────
def test_uow_rollback_is_explicit_and_clean(db: Database) -> None:
    f = db.unit_of_work_factory()
    with f.begin() as uow:
        uow.snapshots.save("Account", "z", {"x": 1}, 0)
        uow.rollback()
    with f.begin() as uow:
        assert uow.snapshots.load("Account", "z") is None


# ── protocol conformance (structural typing verified by mypy) ────────────────
def test_adapter_satisfies_ports(db: Database) -> None:
    f = db.unit_of_work_factory()
    with f.begin() as uow:
        # Structural conformance is checked by mypy via these typed bindings.
        typed_uow: UnitOfWork = uow
        store: SnapshotStore = typed_uow.snapshots
        outbox: EventOutbox = typed_uow.events
        assert store.load("Account", "missing") is None
        outbox.add(_PROBE_EVENT)
        typed_uow.rollback()
