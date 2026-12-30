"""Unit tests: SimpleMAStrategy (BT-1)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from vektorix.backtest.data import build_synthetic_bars
from vektorix.backtest.strategy import SimpleMAStrategy
from vektorix.core.shared_kernel import Instrument, Side, StrategyInstanceId, Timestamp
from vektorix.ports.market_data import Timeframe

XAUUSD = Instrument("XAUUSD")
SID = StrategyInstanceId("test-ma")
START = Timestamp(datetime(2025, 1, 1, tzinfo=UTC))


def test_no_signal_during_warmup() -> None:
    strat = SimpleMAStrategy(XAUUSD, SID, fast=5, slow=20)
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 19)
    signals = [strat.on_bar(b) for b in bars]
    assert all(s is None for s in signals)


def test_signal_emitted_after_warmup() -> None:
    strat = SimpleMAStrategy(XAUUSD, SID, fast=5, slow=20)
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 50)
    signals = [strat.on_bar(b) for b in bars]
    non_none = [s for s in signals if s is not None]
    assert len(non_none) > 0


def test_signal_has_correct_instrument_and_strategy() -> None:
    strat = SimpleMAStrategy(XAUUSD, SID, fast=5, slow=20)
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 100)
    for bar in bars:
        sig = strat.on_bar(bar)
        if sig is not None:
            assert sig.instrument == XAUUSD
            assert sig.strategy_instance_id == SID
            assert sig.side in (Side.BUY, Side.SELL)
            break


def test_no_duplicate_signals_same_direction() -> None:
    strat = SimpleMAStrategy(XAUUSD, SID, fast=3, slow=5)
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 200)
    last_side = None
    for bar in bars:
        sig = strat.on_bar(bar)
        if sig is not None:
            assert sig.side != last_side, "consecutive same-direction signals emitted"
            last_side = sig.side


def test_fast_must_be_less_than_slow() -> None:
    with pytest.raises(ValueError, match="fast"):
        SimpleMAStrategy(XAUUSD, SID, fast=20, slow=5)


def test_signal_requested_size() -> None:
    lot = Decimal("0.05")
    strat = SimpleMAStrategy(XAUUSD, SID, fast=5, slow=20, lot_size=lot)
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 100)
    for bar in bars:
        sig = strat.on_bar(bar)
        if sig is not None:
            assert sig.requested_size is not None
            assert sig.requested_size.value == lot
            break
