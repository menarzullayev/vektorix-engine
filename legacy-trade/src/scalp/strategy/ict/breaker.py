from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from scalp.core.events import Bar
from scalp.strategy.ict.order_blocks import OBKind, OrderBlock
from scalp.strategy.ict.structure import StructureEvent, StructureEventType


class BreakerKind(str, Enum):
    BULLISH_BREAKER = "bullish_breaker"
    BEARISH_BREAKER = "bearish_breaker"


@dataclass(frozen=True, slots=True)
class BreakerBlock:
    kind: BreakerKind
    origin_index: int
    origin_time: datetime
    zone_low: float
    zone_high: float
    midpoint: float
    failed_ob_index: int


def detect_breaker_blocks(
    bars: list[Bar],
    obs: list[OrderBlock],
    events: list[StructureEvent],
) -> list[BreakerBlock]:
    breakers: list[BreakerBlock] = []
    for ob in obs:
        if not ob.mitigated:
            continue
        opposite_break = _find_opposite_break_after(bars, events, ob)
        if opposite_break is None:
            continue
        if ob.kind == OBKind.BULLISH:
            breakers.append(
                BreakerBlock(
                    kind=BreakerKind.BEARISH_BREAKER,
                    origin_index=ob.origin_index,
                    origin_time=ob.origin_time,
                    zone_low=ob.zone_low,
                    zone_high=ob.zone_high,
                    midpoint=ob.midpoint,
                    failed_ob_index=ob.origin_index,
                )
            )
        else:
            breakers.append(
                BreakerBlock(
                    kind=BreakerKind.BULLISH_BREAKER,
                    origin_index=ob.origin_index,
                    origin_time=ob.origin_time,
                    zone_low=ob.zone_low,
                    zone_high=ob.zone_high,
                    midpoint=ob.midpoint,
                    failed_ob_index=ob.origin_index,
                )
            )
    return breakers


def _find_opposite_break_after(
    bars: list[Bar],
    events: list[StructureEvent],
    ob: OrderBlock,
) -> StructureEvent | None:
    target_events = (
        (StructureEventType.BOS_DOWN, StructureEventType.MSS_DOWN, StructureEventType.CHOCH_DOWN)
        if ob.kind == OBKind.BULLISH
        else (StructureEventType.BOS_UP, StructureEventType.MSS_UP, StructureEventType.CHOCH_UP)
    )
    for event in events:
        if event.at_index > ob.origin_index + 2 and event.event_type in target_events:
            return event
    return None
