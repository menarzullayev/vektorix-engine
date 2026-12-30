from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from scalp.config.models import StoreCapacityConfig
from scalp.core.events import ALL_TIMEFRAMES, Bar, Timeframe
from scalp.data.store import MultiTimeframeStore


def _make_bar(t: datetime, c: float = 2400.0) -> Bar:
    return Bar(time=t, open=c, high=c + 1, low=c - 1, close=c, tick_volume=100)


def _capacity(small: int = 10) -> StoreCapacityConfig:
    return StoreCapacityConfig(
        W1=small, D1=small, H4=small, H1=small, M15=small, M5=small, M1=small
    )


def test_store_initializes_all_timeframes() -> None:
    store = MultiTimeframeStore(_capacity())
    for tf in ALL_TIMEFRAMES:
        assert store.size(tf) == 0
        assert store.last(tf) is None


def test_append_and_get() -> None:
    store = MultiTimeframeStore(_capacity())
    t = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    bar = _make_bar(t)
    store.append(Timeframe.M5, bar)
    assert store.size(Timeframe.M5) == 1
    assert store.last(Timeframe.M5) == bar
    assert store.get(Timeframe.M5) == [bar]


def test_ring_buffer_overwrites_oldest() -> None:
    store = MultiTimeframeStore(_capacity(small=3))
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    for i in range(5):
        store.append(Timeframe.M1, _make_bar(t0 + timedelta(minutes=i), c=2400 + i))
    assert store.size(Timeframe.M1) == 3
    bars = store.get(Timeframe.M1)
    assert [b.close for b in bars] == [2402.0, 2403.0, 2404.0]


def test_replace_clears_and_loads() -> None:
    store = MultiTimeframeStore(_capacity())
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    bars = [_make_bar(t0 + timedelta(minutes=i), c=2400 + i) for i in range(5)]
    store.replace(Timeframe.M1, bars)
    assert store.size(Timeframe.M1) == 5
    store.replace(Timeframe.M1, bars[:2])
    assert store.size(Timeframe.M1) == 2


def test_get_last_n() -> None:
    store = MultiTimeframeStore(_capacity())
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    bars = [_make_bar(t0 + timedelta(minutes=i), c=2400 + i) for i in range(10)]
    store.replace(Timeframe.M5, bars)
    last3 = store.get(Timeframe.M5, n=3)
    assert len(last3) == 3
    assert [b.close for b in last3] == [2407.0, 2408.0, 2409.0]


def test_is_warm() -> None:
    store = MultiTimeframeStore(_capacity(small=20))
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    for i in range(5):
        store.append(Timeframe.M5, _make_bar(t0 + timedelta(minutes=i)))
    assert store.is_warm(Timeframe.M5, 10) is False
    for i in range(5, 15):
        store.append(Timeframe.M5, _make_bar(t0 + timedelta(minutes=i)))
    assert store.is_warm(Timeframe.M5, 10) is True
    assert store.is_warm(Timeframe.M5, 20) is False


def test_timeframe_minutes_values() -> None:
    assert Timeframe.M1.minutes == 1
    assert Timeframe.M5.minutes == 5
    assert Timeframe.M15.minutes == 15
    assert Timeframe.H1.minutes == 60
    assert Timeframe.H4.minutes == 240
    assert Timeframe.D1.minutes == 1440
    assert Timeframe.W1.minutes == 10080
