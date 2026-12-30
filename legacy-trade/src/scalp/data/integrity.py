from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from scalp.core.events import Bar, Timeframe


@dataclass(frozen=True, slots=True)
class GapReport:
    timeframe: Timeframe
    prev_bar_time: datetime
    next_bar_time: datetime
    expected_gap_minutes: int
    actual_gap_minutes: int
    is_weekend_gap: bool


def detect_gaps(bars: list[Bar], tf: Timeframe) -> list[GapReport]:
    if len(bars) < 2:
        return []
    expected = tf.minutes
    reports: list[GapReport] = []
    for prev, curr in zip(bars, bars[1:], strict=False):
        actual_min = int((curr.time - prev.time).total_seconds() // 60)
        if actual_min == expected:
            continue
        if _is_weekend_gap(prev.time, curr.time, tf):
            reports.append(
                GapReport(
                    timeframe=tf,
                    prev_bar_time=prev.time,
                    next_bar_time=curr.time,
                    expected_gap_minutes=expected,
                    actual_gap_minutes=actual_min,
                    is_weekend_gap=True,
                )
            )
            continue
        reports.append(
            GapReport(
                timeframe=tf,
                prev_bar_time=prev.time,
                next_bar_time=curr.time,
                expected_gap_minutes=expected,
                actual_gap_minutes=actual_min,
                is_weekend_gap=False,
            )
        )
    return reports


def _is_weekend_gap(prev_t: datetime, curr_t: datetime, tf: Timeframe) -> bool:
    delta = curr_t - prev_t
    if delta > timedelta(hours=24) and prev_t.weekday() == 4:
        return True
    if delta > timedelta(hours=24) and prev_t.weekday() == 5:
        return True
    if tf in (Timeframe.D1, Timeframe.W1):
        return False
    return False


def non_weekend_gaps(bars: list[Bar], tf: Timeframe) -> list[GapReport]:
    return [g for g in detect_gaps(bars, tf) if not g.is_weekend_gap]
