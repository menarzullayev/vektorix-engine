from __future__ import annotations

from datetime import datetime, timedelta, timezone

from scalp.core.events import Bar, Timeframe
from scalp.data.integrity import detect_gaps, non_weekend_gaps


def _bar(t: datetime) -> Bar:
    return Bar(time=t, open=1.0, high=1.0, low=1.0, close=1.0, tick_volume=1)


def test_no_gaps_returns_empty() -> None:
    t0 = datetime(2026, 5, 12, 12, 0, tzinfo=timezone.utc)
    bars = [_bar(t0 + timedelta(minutes=i)) for i in range(10)]
    assert detect_gaps(bars, Timeframe.M1) == []


def test_detect_simple_gap() -> None:
    t0 = datetime(2026, 5, 12, 12, 0, tzinfo=timezone.utc)
    bars = [_bar(t0), _bar(t0 + timedelta(minutes=1)), _bar(t0 + timedelta(minutes=5))]
    gaps = detect_gaps(bars, Timeframe.M1)
    assert len(gaps) == 1
    assert gaps[0].actual_gap_minutes == 4
    assert gaps[0].expected_gap_minutes == 1
    assert gaps[0].is_weekend_gap is False


def test_friday_to_monday_is_weekend_gap() -> None:
    friday_close = datetime(2026, 5, 15, 20, 55, tzinfo=timezone.utc)
    monday_open = datetime(2026, 5, 18, 22, 0, tzinfo=timezone.utc)
    bars = [_bar(friday_close), _bar(monday_open)]
    gaps = detect_gaps(bars, Timeframe.M5)
    assert len(gaps) == 1
    assert gaps[0].is_weekend_gap is True
    assert non_weekend_gaps(bars, Timeframe.M5) == []


def test_empty_input_returns_empty() -> None:
    assert detect_gaps([], Timeframe.M1) == []
    assert detect_gaps([_bar(datetime(2026, 5, 12, 12, 0, tzinfo=timezone.utc))], Timeframe.M1) == []
