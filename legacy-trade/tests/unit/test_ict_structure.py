from __future__ import annotations

from datetime import datetime, timedelta, timezone

from scalp.core.events import Bar
from scalp.strategy.ict.structure import (
    StructureEventType,
    StructurePoint,
    atr_simple,
    current_bias,
    detect_structure_events,
    find_swings,
)


def _make_bars(prices: list[float]) -> list[Bar]:
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    return [
        Bar(time=t0 + timedelta(minutes=i), open=p, high=p + 1, low=p - 1, close=p, tick_volume=100)
        for i, p in enumerate(prices)
    ]


def test_find_swings_basic_high_and_low() -> None:
    prices = [100.0, 101.0, 102.0, 103.0, 102.0, 101.0, 100.0]
    bars = _make_bars(prices)
    swings = find_swings(bars, n=2)
    high_count = sum(1 for s in swings if s.kind == StructurePoint.SWING_HIGH)
    assert high_count >= 1


def test_find_swings_empty_when_too_few_bars() -> None:
    bars = _make_bars([100.0, 101.0])
    assert find_swings(bars, n=2) == []


def test_detect_bos_up_in_uptrend() -> None:
    bars: list[Bar] = []
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    seq = [100.0, 102.0, 101.0, 104.0, 103.0, 106.0, 105.0, 108.0]
    for i, p in enumerate(seq):
        bars.append(
            Bar(time=t0 + timedelta(minutes=i), open=p - 0.5, high=p + 1, low=p - 1, close=p, tick_volume=100)
        )
    swings = find_swings(bars, n=1)
    events = detect_structure_events(bars, swings)
    assert any(e.event_type == StructureEventType.BOS_UP for e in events)


def test_current_bias_returns_none_for_no_events() -> None:
    assert current_bias([]) is None


def test_atr_simple_minimal() -> None:
    bars = _make_bars([100.0 + i * 0.5 for i in range(20)])
    atr = atr_simple(bars, period=14)
    assert atr > 0
