"""Failure-path: the legacy phantom-closure class must be UNREPRESENTABLE.

Legacy collapsed ``positions_get() -> None`` (unreachable) with ``() `` (flat),
so a disconnect looked like "no positions" and the bot closed/abandoned tracking
of live positions (phantom closure, I-010/I-011, AC-7). At the contract level
(BP-1) this must be impossible to express, not merely discouraged.

This suite asserts the *type* makes the bug impossible — there is no value of
``BrokerReadResult`` that is both "unreachable" and "looks empty".
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from vektorix.core.shared_kernel import (
    BrokerPositionId,
    IdempotencyKey,
    Instrument,
    Price,
    Quantity,
    Side,
    Timestamp,
)
from vektorix.ports import SubmitOutcome, SubmitResult, UnknownReason
from vektorix.ports.broker import (
    BrokerPosition,
    BrokerReadResult,
    BrokerUnreachableError,
)

TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))


def _pos() -> BrokerPosition:
    return BrokerPosition(
        position_id=BrokerPositionId("p-1"),
        instrument=Instrument("XAUUSD"),
        side=Side.BUY,
        volume=Quantity(Decimal("0.10")),
        entry_price=Price(Decimal("1900.00")),
        client_key=IdempotencyKey("oi-1"),
    )


def test_flat_is_not_unreachable() -> None:
    flat: BrokerReadResult[BrokerPosition] = BrokerReadResult.reached([])
    assert flat.is_flat is True
    assert flat.is_unreachable is False
    assert flat.items() == ()  # reachable & empty → safe to read, it's genuinely flat


def test_unreachable_is_not_flat() -> None:
    down = BrokerReadResult[BrokerPosition].unreachable()
    assert down.is_unreachable is True
    assert down.is_flat is False  # <-- the crucial line: unreachable is NEVER flat


def test_unreachable_read_raises_not_empty() -> None:
    down = BrokerReadResult[BrokerPosition].unreachable()
    # You cannot iterate an unreachable result as if it were empty.
    with pytest.raises(BrokerUnreachableError):
        down.items()


def test_reachable_with_positions() -> None:
    res = BrokerReadResult.reached([_pos()])
    assert res.is_flat is False
    assert res.is_unreachable is False
    assert len(res.items()) == 1


def test_illegal_states_cannot_be_constructed() -> None:
    from vektorix.core.shared_kernel import ContractError

    # reachable but no items, or unreachable but carrying items — both impossible
    with pytest.raises(ContractError):
        BrokerReadResult(reachable=True, _items=None)
    with pytest.raises(ContractError):
        BrokerReadResult(reachable=False, _items=())


def test_unknown_submit_is_never_silently_a_failure() -> None:
    """UNKNOWN must stay UNKNOWN with a reason — never collapsed to REJECTED."""
    r = SubmitResult.unknown(UnknownReason.CONNECTION_LOST)
    assert r.outcome is SubmitOutcome.UNKNOWN
    assert r.unknown_reason is UnknownReason.CONNECTION_LOST
    assert r.order_ticket is None and r.position_id is None
