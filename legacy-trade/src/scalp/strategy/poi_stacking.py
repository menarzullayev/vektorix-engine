from __future__ import annotations

from dataclasses import dataclass

from scalp.strategy.ict.fvg import FVG, FVGKind
from scalp.strategy.ict.htf_liquidity import HTFLevel
from scalp.strategy.ict.order_blocks import OBKind, OrderBlock
from scalp.strategy.signal import SignalDirection


@dataclass(frozen=True, slots=True)
class StackAnalysis:
    overlap_count: int
    has_ob: bool
    has_fvg: bool
    has_htf_level: bool
    htf_kind: str
    stack_score: int
    notes: list[str]


def analyze_poi_stack(
    direction: SignalDirection,
    poi_low: float,
    poi_high: float,
    all_obs: list[OrderBlock],
    all_fvgs: list[FVG],
    htf_levels: list[HTFLevel],
    overlap_tolerance: float = 0.5,
) -> StackAnalysis:
    notes: list[str] = []
    target_ob_kind = OBKind.BULLISH if direction == SignalDirection.LONG else OBKind.BEARISH
    target_fvg_kind = (
        FVGKind.BULLISH if direction == SignalDirection.LONG else FVGKind.BEARISH
    )

    overlapping_obs = [
        ob
        for ob in all_obs
        if ob.kind == target_ob_kind
        and not ob.mitigated
        and _zones_overlap(poi_low, poi_high, ob.zone_low, ob.zone_high)
    ]
    has_ob = len(overlapping_obs) >= 1
    if len(overlapping_obs) >= 2:
        notes.append(f"{len(overlapping_obs)} overlapping OBs")

    overlapping_fvgs = [
        fvg
        for fvg in all_fvgs
        if fvg.kind == target_fvg_kind
        and not fvg.filled
        and _zones_overlap(poi_low, poi_high, fvg.zone_low, fvg.zone_high)
    ]
    has_fvg = len(overlapping_fvgs) >= 1
    if len(overlapping_fvgs) >= 1:
        notes.append(f"{len(overlapping_fvgs)} overlapping FVGs")

    htf_match = None
    for lvl in htf_levels:
        if poi_low - overlap_tolerance <= lvl.price <= poi_high + overlap_tolerance:
            htf_match = lvl
            break
    has_htf_level = htf_match is not None
    htf_kind = htf_match.kind.value if htf_match else ""
    if htf_match:
        notes.append(f"HTF {htf_match.kind.value} @ {htf_match.price:.2f}")

    overlap_count = int(has_ob) + int(has_fvg) + int(has_htf_level)

    if overlap_count >= 3:
        stack_score = 4
    elif overlap_count == 2:
        stack_score = 2
    elif overlap_count == 1:
        stack_score = 0
    else:
        stack_score = 0

    return StackAnalysis(
        overlap_count=overlap_count,
        has_ob=has_ob,
        has_fvg=has_fvg,
        has_htf_level=has_htf_level,
        htf_kind=htf_kind,
        stack_score=stack_score,
        notes=notes,
    )


def _zones_overlap(a_low: float, a_high: float, b_low: float, b_high: float) -> bool:
    return not (a_high < b_low or b_high < a_low)
