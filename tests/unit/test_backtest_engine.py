"""Unit tests: BarReplayEngine + MockClock integration (BT-1)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from vektorix.backtest.clock import MockClock
from vektorix.backtest.data import build_synthetic_bars
from vektorix.backtest.engine import BarReplayEngine
from vektorix.core.shared_kernel import Instrument, Timestamp
from vektorix.ports.market_data import Bar, Timeframe

XAUUSD = Instrument("XAUUSD")
START = Timestamp(datetime(2025, 1, 1, tzinfo=UTC))


def _bars(n: int) -> list[Bar]:
    return build_synthetic_bars(XAUUSD, Timeframe.H1, START, n)


def test_engine_requires_at_least_one_bar() -> None:
    clock = MockClock(START)
    with pytest.raises(ValueError):
        BarReplayEngine(clock, [])


def test_engine_total_matches_bar_count() -> None:
    clock = MockClock(START)
    engine = BarReplayEngine(clock, _bars(10))
    assert engine.total == 10


def test_engine_advances_clock_per_bar() -> None:
    bars = _bars(5)
    clock = MockClock(bars[0].timestamp)
    engine = BarReplayEngine(clock, bars)
    seen = []
    for _bar in engine:
        seen.append(clock.now())
    assert len(seen) == 5
    for bar, ts in zip(bars, seen, strict=True):
        assert ts == bar.timestamp


def test_engine_done_after_full_run() -> None:
    clock = MockClock(START)
    engine = BarReplayEngine(clock, _bars(5))
    engine.run(lambda _: None)
    assert engine.done
    assert engine.position == 5


def test_engine_step_returns_none_when_done() -> None:
    clock = MockClock(START)
    engine = BarReplayEngine(clock, _bars(2))
    engine.step()
    engine.step()
    assert engine.step() is None


def test_engine_run_callback_called_for_each_bar() -> None:
    clock = MockClock(START)
    bars = _bars(20)
    engine = BarReplayEngine(clock, bars)
    called: list[Bar] = []
    engine.run(called.append)
    assert len(called) == 20
    assert [b.timestamp for b in called] == [b.timestamp for b in bars]


def test_engine_replay_is_deterministic() -> None:
    bars = _bars(50)
    results_a: list[Timestamp] = []
    results_b: list[Timestamp] = []

    clock_a = MockClock(bars[0].timestamp)
    BarReplayEngine(clock_a, bars).run(lambda b: results_a.append(b.timestamp))

    clock_b = MockClock(bars[0].timestamp)
    BarReplayEngine(clock_b, bars).run(lambda b: results_b.append(b.timestamp))

    assert results_a == results_b
