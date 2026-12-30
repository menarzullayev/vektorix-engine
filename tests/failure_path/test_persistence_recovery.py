"""Failure-path: crash recovery, atomicity, and at-least-once outbox (ADR-008).

These prove the durability guarantees everything downstream relies on:
- a committed snapshot + its events survive a crash (no event replay needed, RR-2);
- a Unit of Work that raises persists NOTHING (no partial transition, RR-1/PER-5);
- a forgotten commit persists nothing;
- events left unrelayed by a crash are still there afterwards (at-least-once, PER-3).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from vektorix.adapters.persistence import Database
from vektorix.core.shared_kernel import (
    DomainEvent,
    DomainEventType,
    EventId,
    Timestamp,
)

TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))


def _event(eid: str) -> DomainEvent:
    return DomainEvent(
        event_id=EventId(eid),
        event_type=DomainEventType.ORDER_SUBMITTED,
        occurred_at=TS,
        payload={"client_key": eid, "volume": Decimal("0.10")},
    )


def test_committed_state_and_events_survive_crash(tmp_path: Path) -> None:
    path = tmp_path / "crash.sqlite"
    db = Database.open(path)
    f = db.unit_of_work_factory()
    with f.begin("acct") as uow:
        uow.snapshots.save("Account", "acct", {"peak_equity": Decimal("3000")}, 0)
        uow.events.add(_event("oi-1"))
        uow.commit()
    db.close()  # simulate process crash BEFORE the outbox is relayed

    # Reopen from disk — durable state + unrelayed events must still be present.
    db2 = Database.open(path)
    f2 = db2.unit_of_work_factory()
    with f2.begin("acct") as uow:
        snap = uow.snapshots.load("Account", "acct")
    assert snap is not None
    assert snap.state["peak_equity"] == Decimal("3000")  # HWM durable (ADR-006)

    relay = db2.outbox_relay()
    pending = relay.unrelayed()
    assert [e.event_id for e in pending] == ["oi-1"]  # at-least-once: not lost
    relay.mark_relayed(["oi-1"])
    assert relay.unrelayed() == []
    db2.close()


def test_exception_rolls_back_state_and_events_atomically(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "atomic.sqlite")
    f = db.unit_of_work_factory()
    with pytest.raises(RuntimeError), f.begin("acct") as uow:
        uow.snapshots.save("Account", "acct", {"x": 1}, 0)
        uow.events.add(_event("oi-2"))
        raise RuntimeError("boom before commit")
    # Neither the state nor the event was persisted (co-commit atomicity).
    with f.begin("acct") as uow:
        assert uow.snapshots.load("Account", "acct") is None
    assert db.outbox_relay().unrelayed() == []


def test_forgotten_commit_persists_nothing(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "forgot.sqlite")
    f = db.unit_of_work_factory()
    with f.begin("acct") as uow:
        uow.snapshots.save("Account", "acct", {"x": 1}, 0)
        uow.events.add(_event("oi-3"))
        # no commit() — exiting must roll back
    with f.begin("acct") as uow:
        assert uow.snapshots.load("Account", "acct") is None
    assert db.outbox_relay().unrelayed() == []


def test_write_ahead_record_is_durable_before_side_effect(tmp_path: Path) -> None:
    """Models OrderIntent write-ahead (PER-1): the SUBMIT_ATTEMPTED marker is
    durable the instant it commits, so a crash 'mid-submit' still finds it."""
    path = tmp_path / "wal.sqlite"
    db = Database.open(path)
    f = db.unit_of_work_factory()
    with f.begin("acct") as uow:
        uow.snapshots.save(
            "OrderIntent", "oi-7", {"state": "SUBMIT_ATTEMPTED", "client_key": "oi-7"}, 0
        )
        uow.commit()  # committed BEFORE the (hypothetical) order_send
    db.close()  # crash exactly here

    db2 = Database.open(path)
    with db2.unit_of_work_factory().begin("acct") as uow:
        snap = uow.snapshots.load("OrderIntent", "oi-7")
    assert snap is not None
    assert snap.state["state"] == "SUBMIT_ATTEMPTED"  # recoverable → reconcile resolves it
    db2.close()
