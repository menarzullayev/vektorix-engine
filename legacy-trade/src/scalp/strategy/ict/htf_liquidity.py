from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from scalp.core.events import Bar


class HTFLevelKind(str, Enum):
    PDH = "previous_day_high"
    PDL = "previous_day_low"
    PWH = "previous_week_high"
    PWL = "previous_week_low"
    PMH = "previous_month_high"
    PML = "previous_month_low"
    DAILY_OPEN = "daily_open"
    WEEKLY_OPEN = "weekly_open"


@dataclass(frozen=True, slots=True)
class HTFLevel:
    kind: HTFLevelKind
    price: float
    source_time: datetime
    swept: bool = False


def previous_day_levels(daily_bars: list[Bar]) -> tuple[HTFLevel, HTFLevel] | None:
    if len(daily_bars) < 2:
        return None
    prev = daily_bars[-2]
    return (
        HTFLevel(kind=HTFLevelKind.PDH, price=prev.high, source_time=prev.time),
        HTFLevel(kind=HTFLevelKind.PDL, price=prev.low, source_time=prev.time),
    )


def previous_week_levels(weekly_bars: list[Bar]) -> tuple[HTFLevel, HTFLevel] | None:
    if len(weekly_bars) < 2:
        return None
    prev = weekly_bars[-2]
    return (
        HTFLevel(kind=HTFLevelKind.PWH, price=prev.high, source_time=prev.time),
        HTFLevel(kind=HTFLevelKind.PWL, price=prev.low, source_time=prev.time),
    )


def daily_open(daily_bars: list[Bar]) -> HTFLevel | None:
    if not daily_bars:
        return None
    return HTFLevel(
        kind=HTFLevelKind.DAILY_OPEN,
        price=daily_bars[-1].open,
        source_time=daily_bars[-1].time,
    )


def weekly_open(weekly_bars: list[Bar]) -> HTFLevel | None:
    if not weekly_bars:
        return None
    return HTFLevel(
        kind=HTFLevelKind.WEEKLY_OPEN,
        price=weekly_bars[-1].open,
        source_time=weekly_bars[-1].time,
    )


def near_htf_level(
    price: float, levels: list[HTFLevel], tolerance_usd: float = 1.0
) -> HTFLevel | None:
    for lvl in levels:
        if abs(price - lvl.price) <= tolerance_usd:
            return lvl
    return None


def collect_all_levels(
    daily_bars: list[Bar],
    weekly_bars: list[Bar],
) -> list[HTFLevel]:
    levels: list[HTFLevel] = []
    pd = previous_day_levels(daily_bars)
    if pd:
        levels.extend(pd)
    pw = previous_week_levels(weekly_bars)
    if pw:
        levels.extend(pw)
    do = daily_open(daily_bars)
    if do:
        levels.append(do)
    wo = weekly_open(weekly_bars)
    if wo:
        levels.append(wo)
    return levels
