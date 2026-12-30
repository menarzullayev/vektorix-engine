"""Unit tests: MockClock (BT-1)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from vektorix.backtest.clock import MockClock
from vektorix.core.shared_kernel import Timestamp


def ts(hour: int) -> Timestamp:
    return Timestamp(datetime(2025, 1, 1, hour, tzinfo=UTC))


def test_mock_clock_returns_initial() -> None:
    clock = MockClock(ts(10))
    assert clock.now() == ts(10)


def test_mock_clock_advance_updates_now() -> None:
    clock = MockClock(ts(10))
    clock.advance(ts(11))
    assert clock.now() == ts(11)


def test_mock_clock_advance_same_timestamp_ok() -> None:
    clock = MockClock(ts(10))
    clock.advance(ts(10))  # same timestamp = no-op, not an error


def test_mock_clock_advance_backwards_raises() -> None:
    clock = MockClock(ts(11))
    with pytest.raises(ValueError, match="backwards"):
        clock.advance(ts(10))


def test_mock_clock_multiple_advances() -> None:
    clock = MockClock(ts(0))
    for h in range(1, 25):
        clock.advance(ts(h % 24 if h < 24 else 23))
    assert clock.now().value.hour == 23
