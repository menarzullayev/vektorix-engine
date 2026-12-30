from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from scalp.core.events import Bar
from scalp.strategy.ict.fvg import FVG, FVGKind


class IFVGKind(str, Enum):
    BULLISH_IFVG = "bullish_ifvg"
    BEARISH_IFVG = "bearish_ifvg"


@dataclass(frozen=True, slots=True)
class IFVG:
    kind: IFVGKind
    origin_fvg_index: int
    origin_time: datetime
    zone_low: float
    zone_high: float
    midpoint: float
    inversion_index: int


def detect_inverse_fvgs(bars: list[Bar], fvgs: list[FVG]) -> list[IFVG]:
    ifvgs: list[IFVG] = []
    for fvg in fvgs:
        if not fvg.filled:
            continue
        inversion = _find_inversion_after(bars, fvg)
        if inversion is None:
            continue
        new_kind = (
            IFVGKind.BEARISH_IFVG
            if fvg.kind == FVGKind.BULLISH
            else IFVGKind.BULLISH_IFVG
        )
        ifvgs.append(
            IFVG(
                kind=new_kind,
                origin_fvg_index=fvg.origin_index,
                origin_time=fvg.origin_time,
                zone_low=fvg.zone_low,
                zone_high=fvg.zone_high,
                midpoint=fvg.midpoint,
                inversion_index=inversion,
            )
        )
    return ifvgs


def _find_inversion_after(bars: list[Bar], fvg: FVG) -> int | None:
    fill_index: int | None = None
    for j in range(fvg.origin_index + 2, len(bars)):
        b = bars[j]
        if fvg.kind == FVGKind.BULLISH and b.low <= fvg.zone_low:
            fill_index = j
            break
        if fvg.kind == FVGKind.BEARISH and b.high >= fvg.zone_high:
            fill_index = j
            break

    if fill_index is None:
        return None

    for k in range(fill_index + 1, min(len(bars), fill_index + 10)):
        b = bars[k]
        if fvg.kind == FVGKind.BULLISH and b.close < fvg.zone_low:
            return k
        if fvg.kind == FVGKind.BEARISH and b.close > fvg.zone_high:
            return k
    return None
