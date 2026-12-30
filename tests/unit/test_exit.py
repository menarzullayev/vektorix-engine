"""Unit tests for the P5b exit lifecycle + flatten model."""

from __future__ import annotations

from decimal import Decimal

from vektorix.core.execution import (
    ExitOrder,
    FlattenRequest,
    exit_key_for,
)
from vektorix.core.shared_kernel import (
    AccountId,
    BrokerPositionId,
    Quantity,
    Side,
    StrategyInstanceId,
)


def _exit(side: Side = Side.BUY) -> ExitOrder:
    return ExitOrder(
        target_ticket=BrokerPositionId("p-1"),
        position_side=side,
        strategy_instance_id=StrategyInstanceId("s1"),
    )


def _es(e: ExitOrder) -> str:
    return e.state.value


def _conf(fr: FlattenRequest) -> bool:
    # Plain-bool indirection so mypy does not narrow the property across mutations.
    return fr.is_confirmed


# ── ticket-bound key + reversal-aware side ───────────────────────────────────
def test_exit_key_is_ticket_bound() -> None:
    assert exit_key_for(BrokerPositionId("p-9")).value == "exit-p-9"
    assert _exit().exit_key.value == "exit-p-1"


def test_exit_side_is_opposite() -> None:
    assert _exit(Side.BUY).exit_side is Side.SELL
    assert _exit(Side.SELL).exit_side is Side.BUY


# ── happy path ───────────────────────────────────────────────────────────────
def test_close_happy_path() -> None:
    e = _exit()
    assert _es(e) == "CLOSE_APPROVED"
    e.submit()
    assert _es(e) == "CLOSE_SUBMITTING"
    e.mark_closed()
    assert _es(e) == "CLOSED"


# ── history resolution ───────────────────────────────────────────────────────
def test_still_open_then_resubmit() -> None:
    e = _exit()
    e.submit()
    e.mark_unknown()
    e.resolve_still_open()
    assert e.can_resubmit is True
    e.submit()  # now safe
    assert _es(e) == "CLOSE_SUBMITTING"


def test_partial_close_resolves_remainder() -> None:
    e = _exit()
    e.submit()
    e.mark_unknown()
    e.resolve_partial(Quantity(Decimal("0.05")))
    assert _es(e) == "CLOSE_PARTIAL"
    assert e.can_resubmit is True


# ── flatten (AL-7) ───────────────────────────────────────────────────────────
def test_flatten_confirmed_only_when_all_closed() -> None:
    fr = FlattenRequest(AccountId("a"), target_count=2)
    assert fr.state.value == "INITIATED"
    assert _conf(fr) is False
    assert fr.residual == 2
    fr.mark_one_closed()
    assert _conf(fr) is False
    assert fr.residual == 1
    fr.mark_one_closed()
    assert _conf(fr) is True
    assert fr.residual == 0


def test_flatten_of_zero_positions_is_immediately_confirmed() -> None:
    fr = FlattenRequest(AccountId("a"), target_count=0)
    assert _conf(fr) is True
