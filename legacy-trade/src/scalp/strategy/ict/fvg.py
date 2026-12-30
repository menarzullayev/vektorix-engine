from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from scalp.core.events import Bar


class FVGKind(str, Enum):
    BULLISH = "bullish_fvg"
    BEARISH = "bearish_fvg"


@dataclass(frozen=True, slots=True)
class FVG:
    kind: FVGKind
    origin_index: int
    origin_time: datetime
    zone_low: float
    zone_high: float
    size: float
    filled: bool = False
    midpoint: float = 0.0


def find_fvgs(bars: list[Bar], min_size: float = 0.0) -> list[FVG]:
    fvgs: list[FVG] = []
    for i in range(len(bars) - 2):
        c1, _c2, c3 = bars[i], bars[i + 1], bars[i + 2]
        if c1.high < c3.low:
            size = c3.low - c1.high
            if size >= min_size:
                fvgs.append(
                    FVG(
                        kind=FVGKind.BULLISH,
                        origin_index=i + 1,
                        origin_time=bars[i + 1].time,
                        zone_low=c1.high,
                        zone_high=c3.low,
                        size=size,
                        filled=False,
                        midpoint=(c1.high + c3.low) / 2.0,
                    )
                )
        elif c1.low > c3.high:
            size = c1.low - c3.high
            if size >= min_size:
                fvgs.append(
                    FVG(
                        kind=FVGKind.BEARISH,
                        origin_index=i + 1,
                        origin_time=bars[i + 1].time,
                        zone_low=c3.high,
                        zone_high=c1.low,
                        size=size,
                        filled=False,
                        midpoint=(c3.high + c1.low) / 2.0,
                    )
                )
    return _mark_filled(fvgs, bars)


def _mark_filled(fvgs: list[FVG], bars: list[Bar]) -> list[FVG]:
    result: list[FVG] = []
    for fvg in fvgs:
        filled = False
        for j in range(fvg.origin_index + 2, len(bars)):
            if fvg.kind == FVGKind.BULLISH and bars[j].low <= fvg.zone_low:
                filled = True
                break
            if fvg.kind == FVGKind.BEARISH and bars[j].high >= fvg.zone_high:
                filled = True
                break
        result.append(
            FVG(
                kind=fvg.kind,
                origin_index=fvg.origin_index,
                origin_time=fvg.origin_time,
                zone_low=fvg.zone_low,
                zone_high=fvg.zone_high,
                size=fvg.size,
                filled=filled,
                midpoint=fvg.midpoint,
            )
        )
    return result


def unfilled(fvgs: list[FVG]) -> list[FVG]:
    return [f for f in fvgs if not f.filled]


def latest_for_kind(fvgs: list[FVG], kind: FVGKind) -> FVG | None:
    candidates = [f for f in fvgs if f.kind == kind and not f.filled]
    if not candidates:
        return None
    return max(candidates, key=lambda f: f.origin_index)


def price_in_zone(price: float, fvg: FVG) -> bool:
    return fvg.zone_low <= price <= fvg.zone_high
