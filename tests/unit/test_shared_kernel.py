"""Unit tests for shared-kernel value objects (P1 Core Contracts)."""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from vektorix.core.shared_kernel import (
    ContractError,
    Currency,
    CurrencyMismatchError,
    DomainEvent,
    DomainEventType,
    Duration,
    IdempotencyKey,
    IdempotencyTag,
    Instrument,
    Money,
    Price,
    Quantity,
    Side,
    Signal,
    Timestamp,
)
from vektorix.core.shared_kernel.identifiers import EventId, StrategyInstanceId

UTC_NOW = datetime(2026, 6, 20, 12, 0, tzinfo=UTC)


# ── Currency / Money ─────────────────────────────────────────────────────────
def test_currency_normalizes_and_validates() -> None:
    assert Currency(" usd ").code == "USD"
    with pytest.raises(ContractError):
        Currency("US")
    with pytest.raises(ContractError):
        Currency("US1")


def test_money_rejects_float() -> None:
    with pytest.raises(ContractError):
        Money.of(1.5, Currency("USD"))


def test_money_of_accepts_int_str_and_decimal() -> None:
    assert Money.of(5, Currency("USD")).amount == Decimal(5)
    assert Money.of("5.25", Currency("USD")).amount == Decimal("5.25")
    assert Money(Decimal("5.25"), Currency("USD")).amount == Decimal("5.25")


def test_money_arithmetic_same_currency() -> None:
    usd = Currency("USD")
    assert (Money(Decimal(3), usd) + Money(Decimal(2), usd)).amount == Decimal(5)
    assert (Money(Decimal(3), usd) - Money(Decimal(5), usd)).amount == Decimal(-2)
    assert Money(Decimal(3), usd) > Money(Decimal(2), usd)


def test_money_rejects_cross_currency() -> None:
    with pytest.raises(CurrencyMismatchError):
        Money(Decimal(1), Currency("USD")) + Money(Decimal(1), Currency("EUR"))
    with pytest.raises(CurrencyMismatchError):
        _ = Money(Decimal(1), Currency("USD")) < Money(Decimal(1), Currency("EUR"))


def test_money_can_be_negative() -> None:
    assert Money(Decimal(-7), Currency("USD")).is_negative


# ── Quantity / Price (strictly positive) ─────────────────────────────────────
@pytest.mark.parametrize("bad", [Decimal(0), Decimal(-1)])
def test_quantity_must_be_positive(bad: Decimal) -> None:
    with pytest.raises(ContractError):
        Quantity(bad)


def test_quantity_price_reject_float() -> None:
    with pytest.raises(ContractError):
        Quantity.of(1.0)
    with pytest.raises(ContractError):
        Price.of(1.0)


def test_price_positive() -> None:
    assert Price(Decimal("1900.55")).value == Decimal("1900.55")
    with pytest.raises(ContractError):
        Price(Decimal(0))


# ── Timestamp / Duration ─────────────────────────────────────────────────────
def test_timestamp_rejects_naive() -> None:
    with pytest.raises(ContractError):
        Timestamp(datetime(2026, 6, 20, 12, 0))  # naive


def test_timestamp_normalizes_to_utc() -> None:
    plus2 = timezone(timedelta(hours=2))
    ts = Timestamp(datetime(2026, 6, 20, 14, 0, tzinfo=plus2))
    assert ts.value.tzinfo == UTC
    assert ts.value.hour == 12


def test_duration_nonnegative() -> None:
    assert Duration.from_milliseconds(250).milliseconds == pytest.approx(250)
    with pytest.raises(ContractError):
        Duration(timedelta(seconds=-1))


# ── Instrument / Idempotency ─────────────────────────────────────────────────
def test_instrument_requires_symbol() -> None:
    assert Instrument(" XAUUSD ").symbol == "XAUUSD"
    with pytest.raises(ContractError):
        Instrument("   ")


def test_idempotency_key_nonempty() -> None:
    assert IdempotencyKey("oi-123").value == "oi-123"
    with pytest.raises(ContractError):
        IdempotencyKey("")


def test_idempotency_tag_bounds() -> None:
    assert IdempotencyTag(magic=42, comment_tag="vx-7f3a").comment_tag == "vx-7f3a"
    with pytest.raises(ContractError):
        IdempotencyTag(magic=42, comment_tag="x" * 32)  # too long (truncation risk)
    with pytest.raises(ContractError):
        IdempotencyTag(magic=-1, comment_tag="ok")


# ── Signal ───────────────────────────────────────────────────────────────────
def test_signal_is_frozen_and_carries_attribution() -> None:
    sig = Signal(
        instrument=Instrument("XAUUSD"),
        side=Side.BUY,
        strategy_instance_id=StrategyInstanceId("strat-1"),
        timestamp=Timestamp(UTC_NOW),
    )
    assert sig.strategy_instance_id == "strat-1"
    assert sig.side.opposite is Side.SELL
    with pytest.raises(dataclasses.FrozenInstanceError):
        sig.side = Side.SELL  # type: ignore[misc]


# ── DomainEvent (audit, not truth) ───────────────────────────────────────────
def test_domain_event_payload_must_be_primitive() -> None:
    ev = DomainEvent(
        event_id=EventId("e1"),
        event_type=DomainEventType.SIGNAL_GENERATED,
        occurred_at=Timestamp(UTC_NOW),
        payload={"symbol": "XAUUSD", "qty": Decimal("0.1")},
    )
    assert ev.payload["symbol"] == "XAUUSD"
    # payload is frozen (immutable envelope)
    with pytest.raises(TypeError):
        ev.payload["symbol"] = "EURUSD"  # type: ignore[index]


def test_domain_event_rejects_live_handles() -> None:
    with pytest.raises(ContractError):
        DomainEvent(
            event_id=EventId("e2"),
            event_type=DomainEventType.ORDER_SUBMITTED,
            occurred_at=Timestamp(UTC_NOW),
            payload={"handle": object()},  # not a primitive
        )


# ── finiteness + runtime float guard (capital-integrity firewall) ────────────
@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity", "sNaN"])
def test_money_price_quantity_reject_nonfinite(bad: str) -> None:
    usd = Currency("USD")
    with pytest.raises(ContractError):
        Money.of(bad, usd)
    with pytest.raises(ContractError):
        Price.of(bad)
    with pytest.raises(ContractError):
        Quantity.of(bad)


def test_direct_constructor_rejects_nonfinite_decimal() -> None:
    with pytest.raises(ContractError):
        Money(Decimal("Infinity"), Currency("USD"))
    with pytest.raises(ContractError):
        Price(Decimal("NaN"))
    with pytest.raises(ContractError):
        Quantity(Decimal("Infinity"))


def test_direct_constructors_reject_raw_float_at_runtime() -> None:
    # the no-float law holds at RUNTIME (the ACL boundary), not only at type-check time
    with pytest.raises(ContractError):
        Money(0.1, Currency("USD"))  # type: ignore[arg-type]
    with pytest.raises(ContractError):
        Price(1900.5)  # type: ignore[arg-type]
    with pytest.raises(ContractError):
        Quantity(0.1)  # type: ignore[arg-type]


def test_idempotency_key_normalizes() -> None:
    assert IdempotencyKey("  oi-1  ").value == "oi-1"
