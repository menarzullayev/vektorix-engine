from __future__ import annotations

from datetime import datetime, timedelta, timezone

from scalp.core.events import Bar
from scalp.strategy.ict.fvg import FVGKind, find_fvgs, latest_for_kind, unfilled


def _bar(t: datetime, o: float, h: float, lo: float, c: float) -> Bar:
    return Bar(time=t, open=o, high=h, low=lo, close=c, tick_volume=100)


def test_bullish_fvg_detected() -> None:
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    bars = [
        _bar(t0, 100, 101, 99.5, 100.5),
        _bar(t0 + timedelta(minutes=1), 100.5, 103, 100.4, 102.5),
        _bar(t0 + timedelta(minutes=2), 102.5, 104, 101.5, 103.5),
    ]
    fvgs = find_fvgs(bars)
    bullish = [f for f in fvgs if f.kind == FVGKind.BULLISH]
    assert len(bullish) == 1
    assert bullish[0].zone_low == 101
    assert bullish[0].zone_high == 101.5


def test_bearish_fvg_detected() -> None:
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    bars = [
        _bar(t0, 103, 104, 102.5, 103.5),
        _bar(t0 + timedelta(minutes=1), 103, 103, 100, 100.5),
        _bar(t0 + timedelta(minutes=2), 100.5, 101, 99, 99.5),
    ]
    fvgs = find_fvgs(bars)
    bearish = [f for f in fvgs if f.kind == FVGKind.BEARISH]
    assert len(bearish) == 1
    assert bearish[0].zone_low == 101
    assert bearish[0].zone_high == 102.5


def test_no_fvg_when_continuous_price_action() -> None:
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    bars = [
        _bar(t0, 100, 101, 99, 100.5),
        _bar(t0 + timedelta(minutes=1), 100.5, 101.5, 100, 101),
        _bar(t0 + timedelta(minutes=2), 101, 102, 100.5, 101.5),
    ]
    assert find_fvgs(bars) == []


def test_fvg_min_size_filter() -> None:
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    bars = [
        _bar(t0, 100, 100.1, 99.5, 100.05),
        _bar(t0 + timedelta(minutes=1), 100.05, 100.3, 100.05, 100.2),
        _bar(t0 + timedelta(minutes=2), 100.2, 100.4, 100.15, 100.3),
    ]
    small = find_fvgs(bars, min_size=0.0)
    big = find_fvgs(bars, min_size=10.0)
    assert len(small) == 1
    assert len(big) == 0
