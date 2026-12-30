from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from scalp.core.events import Bar
from scalp.strategy.ict.liquidity import LiquidityKind, LiquidityLevel


class ReclaimQuality(str, Enum):
    NONE = "none"
    WEAK = "weak"
    STRONG = "strong"


@dataclass(frozen=True, slots=True)
class SweepReclaim:
    kind: LiquidityKind
    level_price: float
    sweep_index: int
    sweep_time: datetime
    reclaim_index: int
    reclaim_time: datetime
    reclaim_quality: ReclaimQuality
    wick_size: float
    body_displacement: float


def detect_sweep_reclaim(
    bars: list[Bar],
    levels: list[LiquidityLevel],
    sweep_wick_min: float = 0.0,
    reclaim_window_bars: int = 5,
    require_displacement: bool = True,
    displacement_atr_multiple: float = 1.0,
    atr: float = 0.0,
) -> list[SweepReclaim]:
    results: list[SweepReclaim] = []
    for lvl in levels:
        last_origin = max(lvl.origin_indices) if lvl.origin_indices else 0
        for i in range(last_origin + 1, len(bars)):
            bar = bars[i]
            if lvl.kind == LiquidityKind.BSL:
                if bar.high <= lvl.price:
                    continue
                wick = bar.high - lvl.price
                if wick < sweep_wick_min:
                    continue
                if bar.close >= lvl.price:
                    continue
                reclaim_idx, quality, displacement = _find_reclaim(
                    bars, i, lvl.price, "below", reclaim_window_bars, atr, displacement_atr_multiple
                )
                if reclaim_idx is None or (require_displacement and quality == ReclaimQuality.NONE):
                    continue
                results.append(
                    SweepReclaim(
                        kind=LiquidityKind.BSL,
                        level_price=lvl.price,
                        sweep_index=i,
                        sweep_time=bar.time,
                        reclaim_index=reclaim_idx,
                        reclaim_time=bars[reclaim_idx].time,
                        reclaim_quality=quality,
                        wick_size=wick,
                        body_displacement=displacement,
                    )
                )
                break
            else:
                if bar.low >= lvl.price:
                    continue
                wick = lvl.price - bar.low
                if wick < sweep_wick_min:
                    continue
                if bar.close <= lvl.price:
                    continue
                reclaim_idx, quality, displacement = _find_reclaim(
                    bars, i, lvl.price, "above", reclaim_window_bars, atr, displacement_atr_multiple
                )
                if reclaim_idx is None or (require_displacement and quality == ReclaimQuality.NONE):
                    continue
                results.append(
                    SweepReclaim(
                        kind=LiquidityKind.SSL,
                        level_price=lvl.price,
                        sweep_index=i,
                        sweep_time=bar.time,
                        reclaim_index=reclaim_idx,
                        reclaim_time=bars[reclaim_idx].time,
                        reclaim_quality=quality,
                        wick_size=wick,
                        body_displacement=displacement,
                    )
                )
                break
    return results


def _find_reclaim(
    bars: list[Bar],
    sweep_idx: int,
    level: float,
    target: str,
    window: int,
    atr: float,
    displacement_multiple: float,
) -> tuple[int | None, ReclaimQuality, float]:
    end = min(len(bars), sweep_idx + window + 1)
    for j in range(sweep_idx + 1, end):
        b = bars[j]
        if target == "below" and b.close < level:
            displacement = level - b.close
            quality = (
                ReclaimQuality.STRONG
                if atr > 0 and displacement >= displacement_multiple * atr
                else ReclaimQuality.WEAK
            )
            return j, quality, displacement
        if target == "above" and b.close > level:
            displacement = b.close - level
            quality = (
                ReclaimQuality.STRONG
                if atr > 0 and displacement >= displacement_multiple * atr
                else ReclaimQuality.WEAK
            )
            return j, quality, displacement
    return None, ReclaimQuality.NONE, 0.0


def latest_sweep_reclaim(
    reclaims: list[SweepReclaim],
    current_index: int,
    lookback: int = 10,
    kind: LiquidityKind | None = None,
) -> SweepReclaim | None:
    candidates = [
        r
        for r in reclaims
        if 0 <= current_index - r.sweep_index <= lookback
        and (kind is None or r.kind == kind)
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda r: r.sweep_index)
