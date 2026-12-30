"""Unit tests for the P3 Account aggregate (capital, connection, exposure)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from pathlib import Path

import pytest

from vektorix.adapters.persistence import Database
from vektorix.core.capital import (
    Account,
    AccountRepository,
    ExposureCapExceeded,
    ExposureLedger,
)
from vektorix.core.shared_kernel import (
    AccountId,
    ConnectionState,
    Currency,
    Money,
    ProviderId,
    StrategyInstanceId,
    TenantId,
    Timestamp,
)

USD = Currency("USD")
TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))


class FakeClock:
    def now(self) -> Timestamp:
        return TS


def _cs(a: Account) -> str:
    # Returns a plain str so mypy does not narrow the enum literal across mutations.
    return a.connection_state.value


def _fresh_account() -> Account:
    return Account.open(AccountId("acct-1"), TenantId("t1"), ProviderId("exness"), USD)


def _connected_account() -> Account:
    a = _fresh_account()
    a.begin_reconnect()
    a.transport_restored()
    a.mark_reconciled()
    return a


# ── connection state machine ─────────────────────────────────────────────────
def test_happy_reconnect_path_reaches_connected() -> None:
    # Compare via .value (str) to avoid mypy narrowing the property across mutations.
    a = _fresh_account()
    assert _cs(a) == "DISCONNECTED"
    a.begin_reconnect()
    assert _cs(a) == "RECONNECTING"
    a.transport_restored()
    assert _cs(a) == "RECONCILING"
    a.mark_reconciled()
    assert _cs(a) == "CONNECTED"
    assert a.can_open_new_entry is True
    assert a.is_trading_halted is False


def test_degraded_is_reduce_only() -> None:
    a = _connected_account()
    a.degrade()
    assert _cs(a) == "DEGRADED"
    assert a.can_open_new_entry is False  # reduce-only
    assert a.is_trading_halted is False
    a.recover_from_degraded()
    assert _cs(a) == "CONNECTED"


# ── exposure ledger (I-008/I-012/I-013) ──────────────────────────────────────
def test_exposure_reserve_commit_release() -> None:
    a = _connected_account()
    cap = Money(Decimal("1000"), USD)
    a.reserve_exposure("oi-1", StrategyInstanceId("s1"), Money(Decimal("300"), USD), cap)
    assert a.exposure.total_exposure() == Money(Decimal("300"), USD)
    assert a.exposure.reserved() == Money(Decimal("300"), USD)
    a.commit_exposure("oi-1")
    assert a.exposure.committed() == Money(Decimal("300"), USD)
    a.release_exposure("oi-1")
    assert a.exposure.total_exposure() == Money.zero(USD)


def test_exposure_cap_is_enforced_atomically() -> None:
    a = _connected_account()
    cap = Money(Decimal("500"), USD)
    a.reserve_exposure("oi-1", StrategyInstanceId("s1"), Money(Decimal("400"), USD), cap)
    with pytest.raises(ExposureCapExceeded):
        a.reserve_exposure("oi-2", StrategyInstanceId("s2"), Money(Decimal("200"), USD), cap)
    # the failed reservation left the ledger unchanged
    assert a.exposure.total_exposure() == Money(Decimal("400"), USD)


def test_commit_unknown_reservation_is_idempotent() -> None:
    # commit on a missing key is a no-op (symmetric with release) — a reconcile
    # must never abort over one bookkeeping gap (EXP-3).
    ledger = ExposureLedger(currency=USD)
    assert ledger.commit("nope").total_exposure() == Money.zero(USD)


def test_reserve_is_idempotent_on_same_key() -> None:
    a = _connected_account()
    cap = Money(Decimal("1000"), USD)
    amt = Money(Decimal("100"), USD)
    a.reserve_exposure("oi-1", StrategyInstanceId("s1"), amt, cap)
    a.reserve_exposure("oi-1", StrategyInstanceId("s1"), amt, cap)  # duplicate
    assert a.exposure.total_exposure() == amt  # not doubled


# ── margin floor (I-009) ─────────────────────────────────────────────────────
def test_margin_floor_check() -> None:
    a = _connected_account()
    assert a.is_margin_above_floor(Decimal("500")) is True  # no positions → no constraint


# ── trading snapshot gate (I-017) ────────────────────────────────────────────
def test_trading_snapshot_only_when_connected() -> None:
    a = _connected_account()
    snap = a.trading_snapshot(TS)
    assert snap.is_trading_ready is True
    assert snap.connection_state is ConnectionState.CONNECTED


# ── serialization round-trip ─────────────────────────────────────────────────
def test_account_state_roundtrip() -> None:
    a = _connected_account()
    a.reserve_exposure(
        "oi-1", StrategyInstanceId("s1"), Money(Decimal("250.50"), USD), Money(Decimal("1000"), USD)
    )
    restored = Account.from_state(a.to_state(), a.version)
    assert restored.connection_state is ConnectionState.CONNECTED
    assert restored.exposure.total_exposure() == Money(Decimal("250.50"), USD)


# ── repository round-trip (persistence + outbox) ─────────────────────────────
def test_repository_persists_and_emits_events(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "acct.sqlite")
    clock = FakeClock()
    ids = count(1)
    f = db.unit_of_work_factory()
    with f.begin("acct-1") as uow:
        repo = AccountRepository(uow, clock, lambda: f"ev-{next(ids)}")
        acct = _connected_account()
        repo.save(acct)
        uow.commit()
    with f.begin("acct-1") as uow:
        repo = AccountRepository(uow, clock, lambda: "x")
        loaded = repo.get("acct-1")
    assert loaded is not None
    assert loaded.connection_state is ConnectionState.CONNECTED
    assert loaded.version == 1
    # DISCONNECTED→RECONNECTING (LOST) + RECONCILING (none) + CONNECTED (RESTORED) = 2 events
    assert len(db.outbox_relay().unrelayed()) == 2
