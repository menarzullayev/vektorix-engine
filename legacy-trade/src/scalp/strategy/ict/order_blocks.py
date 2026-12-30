from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from scalp.core.events import Bar
from scalp.strategy.ict.structure import (
    StructureEvent,
    StructureEventType,
)


class OBKind(str, Enum):
    BULLISH = "bullish_ob"
    BEARISH = "bearish_ob"


@dataclass(frozen=True, slots=True)
class OrderBlock:
    kind: OBKind
    origin_index: int
    origin_time: datetime
    zone_low: float
    zone_high: float
    displacement_body: float
    has_fvg: bool
    mitigated: bool = False
    midpoint: float = 0.0

    @classmethod
    def make(
        cls,
        kind: OBKind,
        origin_index: int,
        origin_time: datetime,
        zone_low: float,
        zone_high: float,
        displacement_body: float,
        has_fvg: bool,
    ) -> "OrderBlock":
        midpoint = (zone_low + zone_high) / 2.0
        return cls(
            kind=kind,
            origin_index=origin_index,
            origin_time=origin_time,
            zone_low=zone_low,
            zone_high=zone_high,
            displacement_body=displacement_body,
            has_fvg=has_fvg,
            mitigated=False,
            midpoint=midpoint,
        )


def find_order_blocks(
    bars: list[Bar],
    events: list[StructureEvent],
    displacement_multiple: float = 1.5,
    require_fvg: bool = True,
) -> list[OrderBlock]:
    obs: list[OrderBlock] = []
    for ev in events:
        if ev.event_type in (
            StructureEventType.BOS_UP,
            StructureEventType.MSS_UP,
            StructureEventType.CHOCH_UP,
        ):
            ob = _find_bullish_ob_before(bars, ev, displacement_multiple)
            if ob is None:
                continue
            if require_fvg and not _has_bullish_fvg_after(bars, ob.origin_index):
                continue
            obs.append(ob)
        elif ev.event_type in (
            StructureEventType.BOS_DOWN,
            StructureEventType.MSS_DOWN,
            StructureEventType.CHOCH_DOWN,
        ):
            ob = _find_bearish_ob_before(bars, ev, displacement_multiple)
            if ob is None:
                continue
            if require_fvg and not _has_bearish_fvg_after(bars, ob.origin_index):
                continue
            obs.append(ob)
    return _mark_mitigated(obs, bars)


def _find_bullish_ob_before(
    bars: list[Bar], ev: StructureEvent, displacement_multiple: float
) -> OrderBlock | None:
    for j in range(ev.at_index - 1, max(0, ev.at_index - 30) - 1, -1):
        candle = bars[j]
        if candle.close >= candle.open:
            continue
        next_candle = bars[j + 1] if j + 1 < len(bars) else None
        if next_candle is None:
            continue
        ob_body = abs(candle.open - candle.close)
        next_body = abs(next_candle.close - next_candle.open)
        if next_body < displacement_multiple * ob_body:
            continue
        return OrderBlock.make(
            kind=OBKind.BULLISH,
            origin_index=j,
            origin_time=candle.time,
            zone_low=candle.low,
            zone_high=candle.open,
            displacement_body=next_body,
            has_fvg=False,
        )
    return None


def _find_bearish_ob_before(
    bars: list[Bar], ev: StructureEvent, displacement_multiple: float
) -> OrderBlock | None:
    for j in range(ev.at_index - 1, max(0, ev.at_index - 30) - 1, -1):
        candle = bars[j]
        if candle.close <= candle.open:
            continue
        next_candle = bars[j + 1] if j + 1 < len(bars) else None
        if next_candle is None:
            continue
        ob_body = abs(candle.close - candle.open)
        next_body = abs(next_candle.close - next_candle.open)
        if next_body < displacement_multiple * ob_body:
            continue
        return OrderBlock.make(
            kind=OBKind.BEARISH,
            origin_index=j,
            origin_time=candle.time,
            zone_low=candle.open,
            zone_high=candle.high,
            displacement_body=next_body,
            has_fvg=False,
        )
    return None


def _has_bullish_fvg_after(bars: list[Bar], ob_index: int) -> bool:
    if ob_index + 2 >= len(bars):
        return False
    c1, c3 = bars[ob_index], bars[ob_index + 2]
    return c1.high < c3.low


def _has_bearish_fvg_after(bars: list[Bar], ob_index: int) -> bool:
    if ob_index + 2 >= len(bars):
        return False
    c1, c3 = bars[ob_index], bars[ob_index + 2]
    return c1.low > c3.high


def _mark_mitigated(obs: list[OrderBlock], bars: list[Bar]) -> list[OrderBlock]:
    result: list[OrderBlock] = []
    for ob in obs:
        mitigated = False
        for j in range(ob.origin_index + 2, len(bars)):
            if ob.kind == OBKind.BULLISH and bars[j].close < ob.zone_low:
                mitigated = True
                break
            if ob.kind == OBKind.BEARISH and bars[j].close > ob.zone_high:
                mitigated = True
                break
        if mitigated:
            result.append(
                OrderBlock(
                    kind=ob.kind,
                    origin_index=ob.origin_index,
                    origin_time=ob.origin_time,
                    zone_low=ob.zone_low,
                    zone_high=ob.zone_high,
                    displacement_body=ob.displacement_body,
                    has_fvg=ob.has_fvg,
                    mitigated=True,
                    midpoint=ob.midpoint,
                )
            )
        else:
            result.append(ob)
    return result


def unmitigated(obs: list[OrderBlock]) -> list[OrderBlock]:
    return [o for o in obs if not o.mitigated]


def latest_for_kind(obs: list[OrderBlock], kind: OBKind) -> OrderBlock | None:
    candidates = [o for o in obs if o.kind == kind and not o.mitigated]
    if not candidates:
        return None
    return max(candidates, key=lambda o: o.origin_index)


def price_in_zone(price: float, ob: OrderBlock, tolerance: float = 0.0) -> bool:
    return ob.zone_low - tolerance <= price <= ob.zone_high + tolerance
