from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from scalp.strategy.ict.structure import StructurePoint, Swing


class Zone(str, Enum):
    DISCOUNT = "discount"
    EQUILIBRIUM = "equilibrium"
    PREMIUM = "premium"


@dataclass(frozen=True, slots=True)
class DealingRange:
    low_swing: Swing
    high_swing: Swing
    range_low: float
    range_high: float
    midpoint: float
    ote_low: float
    ote_high: float


def latest_dealing_range(
    swings: list[Swing], ote_low: float = 0.62, ote_high: float = 0.79
) -> DealingRange | None:
    highs = [s for s in swings if s.kind == StructurePoint.SWING_HIGH]
    lows = [s for s in swings if s.kind == StructurePoint.SWING_LOW]
    if not highs or not lows:
        return None
    last_high = max(highs, key=lambda s: s.index)
    last_low = max(lows, key=lambda s: s.index)
    range_high = max(last_high.price, last_low.price)
    range_low = min(last_high.price, last_low.price)
    midpoint = (range_high + range_low) / 2.0
    width = range_high - range_low
    if last_low.index < last_high.index:
        ote_low_price = range_low + (1.0 - ote_high) * width
        ote_high_price = range_low + (1.0 - ote_low) * width
    else:
        ote_low_price = range_low + ote_low * width
        ote_high_price = range_low + ote_high * width
    return DealingRange(
        low_swing=last_low,
        high_swing=last_high,
        range_low=range_low,
        range_high=range_high,
        midpoint=midpoint,
        ote_low=ote_low_price,
        ote_high=ote_high_price,
    )


def classify_price_zone(price: float, dr: DealingRange) -> Zone:
    if price < dr.midpoint:
        return Zone.DISCOUNT
    if price > dr.midpoint:
        return Zone.PREMIUM
    return Zone.EQUILIBRIUM


def in_ote(price: float, dr: DealingRange) -> bool:
    return dr.ote_low <= price <= dr.ote_high
