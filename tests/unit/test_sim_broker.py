"""Unit tests for the SimBrokerAdapter (A-006 — same BrokerPort)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from vektorix.adapters.sim_broker import SimBrokerAdapter
from vektorix.core.shared_kernel import (
    Currency,
    IdempotencyKey,
    IdempotencyTag,
    Instrument,
    Money,
    Quantity,
    Side,
    Timestamp,
)
from vektorix.ports.broker import (
    AccountState,
    BrokerPort,
    OrderRequest,
    OrderType,
    RejectReason,
    SubmitOutcome,
    SubmitResult,
    UnknownReason,
)

USD = Currency("USD")
TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))


def _astate() -> AccountState:
    m = Money(Decimal(3000), USD)
    return AccountState(m, m, Money(Decimal(0), USD), m, USD, TS)


def _req(key: str = "k1") -> OrderRequest:
    return OrderRequest(
        instrument=Instrument("XAUUSD"),
        side=Side.BUY,
        order_type=OrderType.MARKET,
        volume=Quantity(Decimal("0.10")),
        client_key=IdempotencyKey(key),
        idempotency_tag=IdempotencyTag(magic=7, comment_tag="vx-1"),
    )


def test_sim_broker_satisfies_broker_port() -> None:
    broker: BrokerPort = SimBrokerAdapter(_astate())  # structural (mypy) conformance
    assert isinstance(broker, BrokerPort)  # runtime_checkable


def test_submit_fills_and_creates_position() -> None:
    broker = SimBrokerAdapter(_astate())
    result = broker.submit(_req())
    assert result.outcome is SubmitOutcome.ACCEPTED
    assert result.position_id is not None
    positions = broker.list_positions()
    assert positions.is_flat is False
    assert len(positions.items()) == 1


def test_injected_unknown_does_not_execute() -> None:
    broker = SimBrokerAdapter(_astate())
    broker.fail_next_submit(SubmitResult.unknown(UnknownReason.TIMEOUT))
    result = broker.submit(_req())
    assert result.outcome is SubmitOutcome.UNKNOWN
    assert broker.list_positions().is_flat is True  # no position created


def test_injected_rejected() -> None:
    broker = SimBrokerAdapter(_astate())
    broker.fail_next_submit(SubmitResult.rejected(RejectReason.NO_MONEY))
    assert broker.submit(_req()).outcome is SubmitOutcome.REJECTED


def test_unreachable_reads_are_none_not_flat() -> None:
    broker = SimBrokerAdapter(_astate())
    broker.set_unreachable(True)
    assert broker.get_account() is None
    assert broker.list_positions().is_unreachable is True
    assert broker.list_positions().is_flat is False  # unreachable ≠ flat


def test_check_order_can_reject() -> None:
    broker = SimBrokerAdapter(_astate())
    assert broker.check_order(_req()).ok is True
    broker.reject_next_check()
    assert broker.check_order(_req()).rejected is True
