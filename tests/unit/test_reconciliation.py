"""Unit tests for the P8 position projection + reconcile (Account.reconcile_positions)."""

from __future__ import annotations

from decimal import Decimal

from vektorix.core.capital import Account, LocalPosition
from vektorix.core.shared_kernel import (
    AccountId,
    BrokerPositionId,
    Currency,
    Price,
    ProviderId,
    Quantity,
    Side,
    StrategyInstanceId,
    TenantId,
)

USD = Currency("USD")


def _connected() -> Account:
    a = Account.open(AccountId("a"), TenantId("t"), ProviderId("p"), USD)
    a.begin_reconnect()
    a.transport_restored()
    a.mark_reconciled()
    return a


def _pos(pid: str) -> LocalPosition:
    return LocalPosition(
        position_id=BrokerPositionId(pid),
        symbol="XAUUSD",
        side=Side.BUY,
        volume=Quantity(Decimal("0.10")),
        entry_price=Price(Decimal("1900")),
        strategy_instance_id=StrategyInstanceId("s1"),
    )


def test_reconcile_adopts_and_closes() -> None:
    a = _connected()
    a.reconcile_positions([_pos("p1"), _pos("p2")])  # adopt both
    assert {str(p.position_id) for p in a.positions} == {"p1", "p2"}
    # p2 absent AND history-confirmed-closed → closed; absent-unconfirmed would be retained
    a.reconcile_positions([_pos("p1")], frozenset({"p2"}))
    assert {str(p.position_id) for p in a.positions} == {"p1"}
    a.reconcile_positions([], frozenset({"p1"}))  # broker flat, p1 confirmed closed
    assert list(a.positions) == []


def test_absent_unconfirmed_position_is_retained() -> None:
    a = _connected()
    a.reconcile_positions([_pos("p1")])
    a.reconcile_positions([], frozenset())  # p1 absent but NOT confirmed closed → retained
    assert {str(p.position_id) for p in a.positions} == {"p1"}  # no phantom close


def test_positions_survive_serialization() -> None:
    a = _connected()
    a.reconcile_positions([_pos("p1")])
    restored = Account.from_state(a.to_state(), a.version)
    assert {str(p.position_id) for p in restored.positions} == {"p1"}
