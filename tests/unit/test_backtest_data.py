"""Unit tests: SyntheticBarBuilder (BT-1)."""

from __future__ import annotations

import itertools
from datetime import UTC, datetime
from decimal import Decimal

from vektorix.backtest.data import build_synthetic_bars
from vektorix.core.shared_kernel import Instrument, Timestamp
from vektorix.ports.market_data import Bar, Timeframe

XAUUSD = Instrument("XAUUSD")
START = Timestamp(datetime(2025, 1, 1, 0, 0, tzinfo=UTC))


def test_bar_count_matches_request() -> None:
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 100)
    assert len(bars) == 100


def test_bars_are_immutable_vo() -> None:
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 5)
    for bar in bars:
        assert isinstance(bar, Bar)
        assert bar.instrument == XAUUSD
        assert bar.timeframe == Timeframe.H1


def test_bars_timestamps_monotonic() -> None:
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 50)
    for a, b in itertools.pairwise(bars):
        assert a.timestamp < b.timestamp


def test_bars_ohlcv_valid() -> None:
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 200)
    for bar in bars:
        assert bar.high >= bar.low
        assert bar.high >= bar.open
        assert bar.high >= bar.close
        assert bar.low <= bar.open
        assert bar.low <= bar.close
        assert bar.volume is not None and bar.volume >= 0


def test_deterministic_same_seed() -> None:
    a = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 50, seed=99)
    b = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 50, seed=99)
    assert [bar.close for bar in a] == [bar.close for bar in b]


def test_different_seeds_produce_different_bars() -> None:
    a = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 50, seed=1)
    b = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 50, seed=2)
    assert [bar.close for bar in a] != [bar.close for bar in b]


def test_prices_stay_positive() -> None:
    bars = build_synthetic_bars(
        XAUUSD, Timeframe.H1, START, 1000, base_price=Decimal("10"), volatility=Decimal("5")
    )
    for bar in bars:
        assert bar.low.value > 0
