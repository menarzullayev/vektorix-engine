"""Failure-path: the exit machine makes position REVERSAL impossible (E1 3b #7)."""

from __future__ import annotations

import pytest

from vektorix.core.execution import (
    ExitOrder,
    ExitResubmitBlocked,
    FlattenRequest,
    ReversalGuardError,
)
from vektorix.core.shared_kernel import AccountId, BrokerPositionId, Side, StrategyInstanceId


def _exit() -> ExitOrder:
    return ExitOrder(
        target_ticket=BrokerPositionId("p-1"),
        position_side=Side.BUY,
        strategy_instance_id=StrategyInstanceId("s1"),
    )


def test_close_unknown_blocks_resend() -> None:
    """A resend while CLOSE_UNKNOWN could open the opposite side — it is forbidden."""
    e = _exit()
    e.submit()
    e.mark_unknown()  # ack lost — did the close happen?
    assert e.can_resubmit is False
    with pytest.raises(ExitResubmitBlocked):
        e.submit()  # <-- the reversal guard (EX-1)


def test_resubmit_only_after_history_confirms_open() -> None:
    e = _exit()
    e.submit()
    e.mark_unknown()
    # cannot resubmit yet
    with pytest.raises(ExitResubmitBlocked):
        e.submit()
    e.resolve_still_open()  # broker history confirms the position is open (EX-3)
    e.submit()  # NOW it is safe


def test_missing_ticket_abandons_close_with_no_new_order() -> None:
    """If the target ticket is gone, the close is abandoned — never reissued (EX-2)."""
    e = _exit()
    e.submit()
    e.mark_unknown()
    with pytest.raises(ReversalGuardError):
        e.resolve_anomaly()  # no new order is ever created


def test_flatten_not_confirmed_while_residual_remains() -> None:
    """FlattenInitiated ≠ FlattenConfirmed — never 'flat' until broker-confirmed (AL-7)."""
    fr = FlattenRequest(AccountId("a"), target_count=3)
    fr.mark_one_closed()
    fr.mark_one_closed()
    assert fr.residual == 1
    assert fr.is_confirmed is False  # one position still open → NOT flat
