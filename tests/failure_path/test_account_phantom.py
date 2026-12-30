"""Failure-path: the Account makes the legacy phantom-closure class impossible.

The legacy bug treated 'connected' as 'reconciled' and traded on a stale/untrusted
projection. The Account forbids the transitions and gates that allowed it:
- you cannot jump to CONNECTED without RECONCILING (CS-1);
- you cannot mint a trading snapshot while not CONNECTED (I-017);
- you cannot open exposure while halted (CS-2);
- concurrent writes are rejected by optimistic version (RR-4).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from vektorix.adapters.persistence import Database
from vektorix.core.capital import (
    Account,
    AccountRepository,
    ConnectionNotReady,
    InvalidConnectionTransition,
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
from vektorix.ports.persistence import ConcurrencyError

USD = Currency("USD")
TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))


class FakeClock:
    def now(self) -> Timestamp:
        return TS


def _account() -> Account:
    return Account.open(AccountId("a"), TenantId("t"), ProviderId("exness"), USD)


def test_reconnecting_cannot_jump_to_connected() -> None:
    a = _account()
    a.begin_reconnect()  # → RECONNECTING
    with pytest.raises(InvalidConnectionTransition):
        a.transition_to(ConnectionState.CONNECTED)  # must pass through RECONCILING
    assert a.connection_state is ConnectionState.RECONNECTING


def test_disconnected_cannot_jump_to_connected() -> None:
    a = _account()
    with pytest.raises(InvalidConnectionTransition):
        a.transition_to(ConnectionState.CONNECTED)


def test_no_trading_snapshot_while_not_connected() -> None:
    a = _account()
    with pytest.raises(ConnectionNotReady):
        a.trading_snapshot(TS)  # DISCONNECTED
    a.begin_reconnect()
    a.transport_restored()  # RECONCILING — transport back but NOT verified
    with pytest.raises(ConnectionNotReady):
        a.trading_snapshot(TS)


def test_cannot_open_exposure_while_halted() -> None:
    a = _account()
    a.begin_reconnect()
    a.transport_restored()  # RECONCILING (halted)
    with pytest.raises(ConnectionNotReady):
        a.reserve_exposure(
            "oi-1", StrategyInstanceId("s1"), Money(Decimal("10"), USD), Money(Decimal("100"), USD)
        )


def test_concurrent_account_write_is_rejected(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "conc.sqlite")
    clock = FakeClock()
    f = db.unit_of_work_factory()
    # seed v1
    with f.begin("a") as uow:
        AccountRepository(uow, clock, lambda: "e").save(_account())
        uow.commit()
    # two readers both load v1
    with f.begin("a") as uow:
        repo = AccountRepository(uow, clock, lambda: "e")
        first = repo.get("a")
        assert first is not None
        first.begin_reconnect()
        repo.save(first)  # → v2
        uow.commit()
    with f.begin("a") as uow:
        repo = AccountRepository(uow, clock, lambda: "e")
        stale = Account.from_state(_account().to_state(), version=1)  # stale v1 handle
        with pytest.raises(ConcurrencyError):
            repo.save(stale)  # expected_version=1 but the store is already at v2
        uow.rollback()
