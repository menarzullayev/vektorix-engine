from __future__ import annotations

from dataclasses import dataclass

from scalp.core.events import Bar


@dataclass(frozen=True, slots=True)
class ADRStatus:
    adr_short: float
    adr_long: float
    today_range: float
    consumed_ratio: float


def compute_adr(daily_bars: list[Bar], lookback: int) -> float:
    if len(daily_bars) < lookback:
        return 0.0
    ranges = [b.high - b.low for b in daily_bars[-lookback:]]
    return sum(ranges) / len(ranges)


def evaluate_adr(
    daily_bars: list[Bar],
    today_bar: Bar | None,
    short_lookback: int = 5,
    long_lookback: int = 20,
) -> ADRStatus:
    adr_short = compute_adr(daily_bars[:-1] if today_bar else daily_bars, short_lookback)
    adr_long = compute_adr(daily_bars[:-1] if today_bar else daily_bars, long_lookback)
    today_range = (today_bar.high - today_bar.low) if today_bar else 0.0
    ref = adr_short if adr_short > 0 else adr_long
    consumed = today_range / ref if ref > 0 else 0.0
    return ADRStatus(
        adr_short=adr_short,
        adr_long=adr_long,
        today_range=today_range,
        consumed_ratio=consumed,
    )
