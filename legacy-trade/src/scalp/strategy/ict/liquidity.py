from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from scalp.core.events import Bar
from scalp.strategy.ict.structure import Swing, StructurePoint


class LiquidityKind(str, Enum):
    BSL = "buy_side_liquidity"
    SSL = "sell_side_liquidity"


@dataclass(frozen=True, slots=True)
class LiquidityLevel:
    kind: LiquidityKind
    price: float
    origin_indices: tuple[int, ...]
    origin_time: datetime
    swept: bool = False
    swept_index: int = -1


@dataclass(frozen=True, slots=True)
class LiquiditySweep:
    kind: LiquidityKind
    level_price: float
    sweep_index: int
    sweep_time: datetime
    wick_excess: float
    retracement_ratio: float


def detect_liquidity_levels(
    swings: list[Swing],
    equal_tolerance: float = 0.0,
) -> list[LiquidityLevel]:
    levels: list[LiquidityLevel] = []
    highs = [s for s in swings if s.kind == StructurePoint.SWING_HIGH]
    lows = [s for s in swings if s.kind == StructurePoint.SWING_LOW]

    for s in highs:
        levels.append(
            LiquidityLevel(
                kind=LiquidityKind.BSL,
                price=s.price,
                origin_indices=(s.index,),
                origin_time=s.time,
            )
        )
    for s in lows:
        levels.append(
            LiquidityLevel(
                kind=LiquidityKind.SSL,
                price=s.price,
                origin_indices=(s.index,),
                origin_time=s.time,
            )
        )

    if equal_tolerance > 0:
        levels = _cluster_equal_levels(levels, equal_tolerance)
    return levels


def _cluster_equal_levels(
    levels: list[LiquidityLevel], tolerance: float
) -> list[LiquidityLevel]:
    by_kind: dict[LiquidityKind, list[LiquidityLevel]] = {
        LiquidityKind.BSL: [],
        LiquidityKind.SSL: [],
    }
    for lv in levels:
        by_kind[lv.kind].append(lv)

    result: list[LiquidityLevel] = []
    for kind, items in by_kind.items():
        sorted_items = sorted(items, key=lambda x: x.price)
        i = 0
        while i < len(sorted_items):
            cluster = [sorted_items[i]]
            j = i + 1
            while j < len(sorted_items) and abs(sorted_items[j].price - cluster[0].price) <= tolerance:
                cluster.append(sorted_items[j])
                j += 1
            if len(cluster) > 1:
                indices: tuple[int, ...] = tuple(idx for c in cluster for idx in c.origin_indices)
                result.append(
                    LiquidityLevel(
                        kind=kind,
                        price=cluster[0].price,
                        origin_indices=indices,
                        origin_time=cluster[0].origin_time,
                    )
                )
            else:
                result.append(cluster[0])
            i = j
    return result


def detect_sweeps(
    bars: list[Bar],
    levels: list[LiquidityLevel],
    wick_excess_min: float = 0.0,
    retracement_min: float = 0.5,
    lookback_after: int = 5,
) -> list[LiquiditySweep]:
    sweeps: list[LiquiditySweep] = []
    for lvl in levels:
        last_origin = max(lvl.origin_indices)
        for i in range(last_origin + 1, len(bars)):
            bar = bars[i]
            if lvl.kind == LiquidityKind.BSL:
                if bar.high <= lvl.price:
                    continue
                wick_excess = bar.high - lvl.price
                if wick_excess < wick_excess_min:
                    continue
                wick_top_distance = bar.high - max(bar.open, bar.close)
                if wick_top_distance / max(1e-9, bar.high - bar.low) < retracement_min:
                    continue
                if bar.close > lvl.price:
                    continue
                sweeps.append(
                    LiquiditySweep(
                        kind=LiquidityKind.BSL,
                        level_price=lvl.price,
                        sweep_index=i,
                        sweep_time=bar.time,
                        wick_excess=wick_excess,
                        retracement_ratio=wick_top_distance / max(1e-9, bar.high - bar.low),
                    )
                )
                break
            else:
                if bar.low >= lvl.price:
                    continue
                wick_excess = lvl.price - bar.low
                if wick_excess < wick_excess_min:
                    continue
                wick_bot_distance = min(bar.open, bar.close) - bar.low
                if wick_bot_distance / max(1e-9, bar.high - bar.low) < retracement_min:
                    continue
                if bar.close < lvl.price:
                    continue
                sweeps.append(
                    LiquiditySweep(
                        kind=LiquidityKind.SSL,
                        level_price=lvl.price,
                        sweep_index=i,
                        sweep_time=bar.time,
                        wick_excess=wick_excess,
                        retracement_ratio=wick_bot_distance / max(1e-9, bar.high - bar.low),
                    )
                )
                break
    return sweeps


def recent_sweep(
    sweeps: list[LiquiditySweep], current_index: int, lookback: int = 10
) -> LiquiditySweep | None:
    candidates = [s for s in sweeps if 0 <= current_index - s.sweep_index <= lookback]
    if not candidates:
        return None
    return max(candidates, key=lambda s: s.sweep_index)
