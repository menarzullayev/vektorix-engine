from __future__ import annotations

import bisect
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from scalp.core.events import Bar


class StructurePoint(str, Enum):
    SWING_HIGH = "swing_high"
    SWING_LOW = "swing_low"


class StructureEventType(str, Enum):
    BOS_UP = "bos_up"
    BOS_DOWN = "bos_down"
    CHOCH_UP = "choch_up"
    CHOCH_DOWN = "choch_down"
    MSS_UP = "mss_up"
    MSS_DOWN = "mss_down"


@dataclass(frozen=True, slots=True)
class Swing:
    index: int
    time: datetime
    price: float
    kind: StructurePoint


@dataclass(frozen=True, slots=True)
class StructureEvent:
    event_type: StructureEventType
    at_index: int
    at_time: datetime
    broken_swing_index: int
    broken_price: float
    displacement_body: float


def find_swings(bars: list[Bar], n: int = 2, magnitude_filter: float = 0.0) -> list[Swing]:
    if len(bars) < 2 * n + 1:
        return []
    swings: list[Swing] = []
    for i in range(n, len(bars) - n):
        high_window = [bars[j].high for j in range(i - n, i + n + 1)]
        low_window = [bars[j].low for j in range(i - n, i + n + 1)]
        center_high = bars[i].high
        center_low = bars[i].low

        is_high = center_high == max(high_window) and high_window.count(center_high) == 1
        is_low = center_low == min(low_window) and low_window.count(center_low) == 1

        if is_high:
            if magnitude_filter > 0 and len(swings) > 0:
                prev_low = next(
                    (s for s in reversed(swings) if s.kind == StructurePoint.SWING_LOW), None
                )
                if prev_low and abs(center_high - prev_low.price) < magnitude_filter:
                    continue
            swings.append(Swing(i, bars[i].time, center_high, StructurePoint.SWING_HIGH))
        elif is_low:
            if magnitude_filter > 0 and len(swings) > 0:
                prev_high = next(
                    (s for s in reversed(swings) if s.kind == StructurePoint.SWING_HIGH), None
                )
                if prev_high and abs(prev_high.price - center_low) < magnitude_filter:
                    continue
            swings.append(Swing(i, bars[i].time, center_low, StructurePoint.SWING_LOW))
    return swings


def detect_structure_events(
    bars: list[Bar],
    swings: list[Swing],
    displacement_threshold: float = 0.0,
) -> list[StructureEvent]:
    if len(bars) < 2 or len(swings) < 2:
        return []

    events: list[StructureEvent] = []
    swing_highs = [s for s in swings if s.kind == StructurePoint.SWING_HIGH]
    swing_lows = [s for s in swings if s.kind == StructurePoint.SWING_LOW]

    direction: str | None = None
    last_higher_low: Swing | None = None
    last_lower_high: Swing | None = None

    for i in range(1, len(bars)):
        curr = bars[i]
        body = abs(curr.close - curr.open)

        last_sh = _last_before(swing_highs, i)
        last_sl = _last_before(swing_lows, i)
        if last_sh and curr.close > last_sh.price:
            if direction == "down":
                ev_type = StructureEventType.MSS_UP if body >= displacement_threshold else StructureEventType.CHOCH_UP
            else:
                ev_type = StructureEventType.BOS_UP
            events.append(
                StructureEvent(ev_type, i, curr.time, last_sh.index, last_sh.price, body)
            )
            direction = "up"
            last_higher_low = last_sl

        if last_sl and curr.close < last_sl.price:
            if direction == "up":
                ev_type = StructureEventType.MSS_DOWN if body >= displacement_threshold else StructureEventType.CHOCH_DOWN
            else:
                ev_type = StructureEventType.BOS_DOWN
            events.append(
                StructureEvent(ev_type, i, curr.time, last_sl.index, last_sl.price, body)
            )
            direction = "down"
            last_lower_high = last_sh

    return events


def _last_before(swings: list[Swing], index: int) -> Swing | None:
    # swings is sorted ascending by .index — use binary search (O(log n) vs O(n))
    pos = bisect.bisect_left(swings, index, key=lambda s: s.index) - 1
    return swings[pos] if pos >= 0 else None


def current_bias(events: list[StructureEvent]) -> str | None:
    if not events:
        return None
    last = events[-1]
    if last.event_type in (
        StructureEventType.BOS_UP,
        StructureEventType.MSS_UP,
        StructureEventType.CHOCH_UP,
    ):
        return "bullish"
    return "bearish"


def atr_simple(bars: list[Bar], period: int = 14) -> float:
    if len(bars) < period + 1:
        return 0.0
    trs: list[float] = []
    for i in range(1, len(bars)):
        tr = max(
            bars[i].high - bars[i].low,
            abs(bars[i].high - bars[i - 1].close),
            abs(bars[i].low - bars[i - 1].close),
        )
        trs.append(tr)
    if len(trs) < period:
        return sum(trs) / max(1, len(trs))
    return sum(trs[-period:]) / period
