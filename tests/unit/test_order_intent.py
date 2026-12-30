"""Unit tests for the P7 OrderIntent entity (ADR-004/007)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from vektorix.core.capital import DiscoveredTickets, OrderIntent
from vektorix.core.capital.order_intent import OrderIntentError
from vektorix.core.shared_kernel import (
    AccountId,
    BrokerDealId,
    BrokerOrderId,
    BrokerPositionId,
    IdempotencyKey,
    Quantity,
    StrategyInstanceId,
)
from vektorix.ports.broker import RejectReason, SubmitResult, UnknownReason


def _oi() -> OrderIntent:
    return OrderIntent.create(IdempotencyKey("k1"), AccountId("a"), StrategyInstanceId("s1"))


def _os(oi: OrderIntent) -> str:
    return oi.state.value


# ── write-ahead + happy fill ─────────────────────────────────────────────────
def test_write_ahead_then_filled() -> None:
    oi = _oi()
    assert _os(oi) == "APPROVED"
    oi.mark_submit_attempted()
    assert _os(oi) == "SUBMIT_ATTEMPTED"
    oi.apply_submit_result(
        SubmitResult.accepted(
            order_ticket=BrokerOrderId("o1"),
            deal_ticket=BrokerDealId("d1"),
            position_id=BrokerPositionId("p1"),
        )
    )
    assert _os(oi) == "FILLED"
    assert oi.position_id == "p1"
    assert oi.is_terminal is True


def test_rejected() -> None:
    oi = _oi()
    oi.mark_submit_attempted()
    oi.apply_submit_result(SubmitResult.rejected(RejectReason.NO_MONEY))
    assert _os(oi) == "REJECTED"


# ── UNKNOWN: blocks resubmit, resolved only by reconcile ─────────────────────
def test_unknown_blocks_resubmit() -> None:
    oi = _oi()
    oi.mark_submit_attempted()
    oi.apply_submit_result(SubmitResult.unknown(UnknownReason.TIMEOUT))
    assert _os(oi) == "UNKNOWN"
    assert oi.blocks_resubmit is True
    # cannot re-attempt a submit from UNKNOWN
    with pytest.raises(OrderIntentError):
        oi.mark_submit_attempted()


def test_unknown_resolved_filled() -> None:
    oi = _oi()
    oi.mark_submit_attempted()
    oi.apply_submit_result(SubmitResult.unknown(UnknownReason.CONNECTION_LOST))
    oi.resolve_filled(position_id=BrokerPositionId("p9"))
    assert _os(oi) == "FILLED"
    assert oi.position_id == "p9"


def test_unknown_resolved_expired() -> None:
    oi = _oi()
    oi.mark_submit_attempted()
    oi.apply_submit_result(SubmitResult.unknown(UnknownReason.NO_DISPATCH))
    oi.resolve_expired()
    assert _os(oi) == "EXPIRED"


# ── ADR-007: duplicate fill → FILLED_DEDUPED ─────────────────────────────────
def test_duplicate_fill_dedup_keeps_one() -> None:
    oi = _oi()
    oi.mark_submit_attempted()
    oi.apply_submit_result(SubmitResult.unknown(UnknownReason.TIMEOUT))
    oi.resolve_duplicate(DiscoveredTickets(("t1", "t2", "t3")))
    assert _os(oi) == "FILLED_DEDUPED"
    assert oi.discovered is not None
    assert oi.discovered.kept == "t1"
    assert oi.discovered.to_flatten == ("t2", "t3")


def test_discovered_tickets_must_be_nonempty() -> None:
    with pytest.raises(ValueError):
        DiscoveredTickets(())


# ── serialization round-trip ─────────────────────────────────────────────────
def test_serialization_roundtrip() -> None:
    oi = _oi()
    oi.mark_submit_attempted()
    oi.apply_submit_result(
        SubmitResult.accepted(
            order_ticket=BrokerOrderId("o1"),
            deal_ticket=BrokerDealId("d1"),
            position_id=BrokerPositionId("p1"),
        )
    )
    restored = OrderIntent.from_state(oi.to_state(), oi.version)
    assert restored.state.value == "FILLED"
    assert restored.position_id == "p1"


def test_partially_filled() -> None:
    oi = _oi()
    oi.mark_submit_attempted()
    oi.apply_submit_result(
        SubmitResult.partially_filled(
            order_ticket=BrokerOrderId("o1"), filled_volume=Quantity(Decimal("0.05"))
        )
    )
    assert _os(oi) == "PARTIALLY_FILLED"
