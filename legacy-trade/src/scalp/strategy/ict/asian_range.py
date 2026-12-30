from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

from scalp.core.events import Bar


@dataclass(frozen=True, slots=True)
class AsianRange:
    high: float
    low: float
    high_time: datetime
    low_time: datetime
    midpoint: float
    width: float
    session_date: datetime


@dataclass(frozen=True, slots=True)
class JudasSwingSignal:
    direction: str
    swept_level: float
    swept_kind: str
    sweep_time: datetime
    reclaim_confirmed: bool
    confidence: float


def compute_asian_range(
    m1_bars: list[Bar],
    session_date: datetime,
    asian_open_hour_utc: int = 0,
    asian_close_hour_utc: int = 6,
) -> AsianRange | None:
    if not m1_bars:
        return None

    session_start = session_date.replace(
        hour=asian_open_hour_utc, minute=0, second=0, microsecond=0
    )
    session_end = session_date.replace(
        hour=asian_close_hour_utc, minute=0, second=0, microsecond=0
    )
    in_session = [b for b in m1_bars if session_start <= b.time < session_end]
    if len(in_session) < 30:
        return None

    high_bar = max(in_session, key=lambda b: b.high)
    low_bar = min(in_session, key=lambda b: b.low)

    return AsianRange(
        high=high_bar.high,
        low=low_bar.low,
        high_time=high_bar.time,
        low_time=low_bar.time,
        midpoint=(high_bar.high + low_bar.low) / 2.0,
        width=high_bar.high - low_bar.low,
        session_date=session_date,
    )


def detect_judas_swing(
    asian_range: AsianRange,
    m1_bars: list[Bar],
    london_open_hour_utc: int = 7,
    detection_window_minutes: int = 90,
    reclaim_required: bool = True,
) -> JudasSwingSignal | None:
    if not m1_bars:
        return None

    session_start = asian_range.session_date.replace(
        hour=london_open_hour_utc, minute=0, second=0, microsecond=0
    )
    session_end = session_start + timedelta(minutes=detection_window_minutes)

    london_bars = [b for b in m1_bars if session_start <= b.time <= session_end]
    if len(london_bars) < 5:
        return None

    high_swept_at: datetime | None = None
    low_swept_at: datetime | None = None
    for b in london_bars:
        if b.high > asian_range.high and high_swept_at is None:
            high_swept_at = b.time
        if b.low < asian_range.low and low_swept_at is None:
            low_swept_at = b.time

    if high_swept_at is None and low_swept_at is None:
        return None

    if high_swept_at and (not low_swept_at or high_swept_at < low_swept_at):
        reclaim = _check_reclaim(london_bars, asian_range.high, "below", high_swept_at)
        if reclaim_required and not reclaim:
            return None
        return JudasSwingSignal(
            direction="short",
            swept_level=asian_range.high,
            swept_kind="asian_high",
            sweep_time=high_swept_at,
            reclaim_confirmed=reclaim,
            confidence=0.8 if reclaim else 0.5,
        )

    if low_swept_at:
        reclaim = _check_reclaim(london_bars, asian_range.low, "above", low_swept_at)
        if reclaim_required and not reclaim:
            return None
        return JudasSwingSignal(
            direction="long",
            swept_level=asian_range.low,
            swept_kind="asian_low",
            sweep_time=low_swept_at,
            reclaim_confirmed=reclaim,
            confidence=0.8 if reclaim else 0.5,
        )

    return None


def _check_reclaim(
    bars: list[Bar], level: float, target: str, after_time: datetime
) -> bool:
    post_sweep = [b for b in bars if b.time > after_time]
    if len(post_sweep) < 2:
        return False
    for b in post_sweep[:10]:
        if target == "above" and b.close > level:
            return True
        if target == "below" and b.close < level:
            return True
    return False
