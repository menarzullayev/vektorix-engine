"""Unit tests for the BrokerPort contract types (P1 Core Contracts)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from vektorix.core.shared_kernel import (
    BrokerOrderId,
    BrokerPositionId,
    ContractError,
    IdempotencyKey,
    IdempotencyTag,
    Instrument,
    Price,
    Quantity,
    Side,
    Timestamp,
)
from vektorix.ports import (
    CheckResult,
    FillingMode,
    OrderRequest,
    OrderType,
    RejectReason,
    SubmitOutcome,
    SubmitResult,
    SymbolSpec,
    UnknownReason,
)

TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))


def _market_request() -> OrderRequest:
    return OrderRequest(
        instrument=Instrument("XAUUSD"),
        side=Side.BUY,
        order_type=OrderType.MARKET,
        volume=Quantity(Decimal("0.10")),
        client_key=IdempotencyKey("oi-1"),
        idempotency_tag=IdempotencyTag(magic=7, comment_tag="vx-1"),
    )


# ── OrderRequest price-field coherence ───────────────────────────────────────
def test_market_request_rejects_limit_or_stop_price() -> None:
    with pytest.raises(ContractError):
        OrderRequest(
            instrument=Instrument("XAUUSD"),
            side=Side.BUY,
            order_type=OrderType.MARKET,
            volume=Quantity(Decimal("0.1")),
            client_key=IdempotencyKey("k"),
            idempotency_tag=IdempotencyTag(magic=1, comment_tag="t"),
            limit_price=Price(Decimal(1900)),
        )


def test_limit_request_requires_limit_price() -> None:
    with pytest.raises(ContractError):
        OrderRequest(
            instrument=Instrument("XAUUSD"),
            side=Side.BUY,
            order_type=OrderType.LIMIT,
            volume=Quantity(Decimal("0.1")),
            client_key=IdempotencyKey("k"),
            idempotency_tag=IdempotencyTag(magic=1, comment_tag="t"),
        )


def test_stop_limit_requires_both() -> None:
    req = OrderRequest(
        instrument=Instrument("XAUUSD"),
        side=Side.SELL,
        order_type=OrderType.STOP_LIMIT,
        volume=Quantity(Decimal("0.1")),
        client_key=IdempotencyKey("k"),
        idempotency_tag=IdempotencyTag(magic=1, comment_tag="t"),
        limit_price=Price(Decimal(1899)),
        stop_price=Price(Decimal(1900)),
    )
    assert req.order_type is OrderType.STOP_LIMIT
    assert req.filling_mode is None  # adapter negotiates (BP-7)


# ── SubmitResult invariants (UNKNOWN never hidden / never fabricated) ─────────
def test_submit_accepted_captures_tickets() -> None:
    r = SubmitResult.accepted(
        order_ticket=BrokerOrderId("o-1"),
        position_id=BrokerPositionId("p-1"),
    )
    assert r.outcome is SubmitOutcome.ACCEPTED
    assert r.position_id == "p-1"
    assert r.unknown_reason is None


def test_submit_unknown_requires_reason() -> None:
    r = SubmitResult.unknown(UnknownReason.TIMEOUT, client_key=IdempotencyKey("k"))
    assert r.outcome is SubmitOutcome.UNKNOWN
    assert r.unknown_reason is UnknownReason.TIMEOUT
    # constructing UNKNOWN without reason is impossible
    with pytest.raises(ContractError):
        SubmitResult(outcome=SubmitOutcome.UNKNOWN)


def test_submit_unknown_cannot_fabricate_ids() -> None:
    with pytest.raises(ContractError):
        SubmitResult(
            outcome=SubmitOutcome.UNKNOWN,
            unknown_reason=UnknownReason.NO_DISPATCH,
            order_ticket=BrokerOrderId("o-9"),  # fabricated → illegal
        )


def test_submit_rejected_requires_reason_no_ids() -> None:
    r = SubmitResult.rejected(RejectReason.NO_MONEY)
    assert r.reject_reason is RejectReason.NO_MONEY
    with pytest.raises(ContractError):
        SubmitResult(outcome=SubmitOutcome.REJECTED)  # no reason
    with pytest.raises(ContractError):
        SubmitResult(
            outcome=SubmitOutcome.REJECTED,
            reject_reason=RejectReason.NO_MONEY,
            position_id=BrokerPositionId("p-1"),  # rejected carries no ids
        )


def test_submit_partial_requires_filled_volume_and_ticket() -> None:
    r = SubmitResult.partially_filled(
        order_ticket=BrokerOrderId("o-2"),
        filled_volume=Quantity(Decimal("0.05")),
    )
    assert r.outcome is SubmitOutcome.PARTIALLY_FILLED
    assert r.filled_volume is not None
    with pytest.raises(ContractError):
        SubmitResult(outcome=SubmitOutcome.PARTIALLY_FILLED, order_ticket=BrokerOrderId("o-3"))


def test_unknown_reason_only_on_unknown() -> None:
    with pytest.raises(ContractError):
        SubmitResult(
            outcome=SubmitOutcome.ACCEPTED,
            order_ticket=BrokerOrderId("o-1"),
            unknown_reason=UnknownReason.TIMEOUT,
        )


# ── CheckResult ──────────────────────────────────────────────────────────────
def test_check_result_ok_and_rejected() -> None:
    assert CheckResult(rejected=False).ok is True
    bad = CheckResult(rejected=True, reason=RejectReason.NO_MONEY)
    assert bad.ok is False
    with pytest.raises(ContractError):
        CheckResult(rejected=True)  # missing reason


# ── SymbolSpec filling-mode negotiation surface ──────────────────────────────
def test_symbol_spec_requires_filling_modes() -> None:
    spec = SymbolSpec(symbol="XAUUSD", filling_modes=frozenset({FillingMode.IOC}))
    assert FillingMode.IOC in spec.filling_modes
    with pytest.raises(ContractError):
        SymbolSpec(symbol="XAUUSD", filling_modes=frozenset())


def test_market_request_builds() -> None:
    assert _market_request().order_type is OrderType.MARKET


def test_rejected_cannot_carry_filled_volume() -> None:
    # REJECTED is a definite no-position outcome — it must not fabricate a fill
    with pytest.raises(ContractError):
        SubmitResult(
            outcome=SubmitOutcome.REJECTED,
            reject_reason=RejectReason.NO_MONEY,
            filled_volume=Quantity(Decimal("0.05")),
        )
