from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from scalp.core.events import Bar, Timeframe
from scalp.monitoring.logger import get_logger
from scalp.strategy.ict.breaker import BreakerBlock, BreakerKind
from scalp.strategy.ict.fvg import FVG, FVGKind
from scalp.strategy.ict.ifvg import IFVG, IFVGKind
from scalp.strategy.ict.order_blocks import OBKind, OrderBlock
from scalp.strategy.signal import SignalDirection

_log = get_logger("strategy")


class POIKind(str, Enum):
    OB = "order_block"
    FVG = "fair_value_gap"
    IFVG = "inverse_fvg"
    BREAKER = "breaker_block"


@dataclass(slots=True)
class TrackedPOI:
    poi_id: str
    kind: POIKind
    direction: SignalDirection
    zone_low: float
    zone_high: float
    midpoint: float
    origin_time: datetime
    origin_tf: Timeframe
    mitigated: bool = False
    last_fired_at: datetime | None = None
    fired_count: int = 0


class POITracker:
    def __init__(
        self,
        per_poi_cooldown_minutes: int = 10,
        max_active_pois: int = 500,
    ) -> None:
        self._pois: dict[str, TrackedPOI] = {}
        self._cooldown = timedelta(minutes=per_poi_cooldown_minutes)
        self._max_active = max_active_pois

    def refresh_from_obs(
        self, obs: list[OrderBlock], tf: Timeframe, current_price: float
    ) -> None:
        for ob in obs:
            poi_id = self._ob_id(ob, tf)
            direction = (
                SignalDirection.LONG
                if ob.kind == OBKind.BULLISH
                else SignalDirection.SHORT
            )
            if poi_id not in self._pois:
                self._pois[poi_id] = TrackedPOI(
                    poi_id=poi_id,
                    kind=POIKind.OB,
                    direction=direction,
                    zone_low=ob.zone_low,
                    zone_high=ob.zone_high,
                    midpoint=ob.midpoint,
                    origin_time=ob.origin_time,
                    origin_tf=tf,
                )
            existing = self._pois[poi_id]
            existing.mitigated = ob.mitigated

    def refresh_from_fvgs(self, fvgs: list[FVG], tf: Timeframe) -> None:
        for fvg in fvgs:
            poi_id = self._fvg_id(fvg, tf)
            direction = (
                SignalDirection.LONG
                if fvg.kind == FVGKind.BULLISH
                else SignalDirection.SHORT
            )
            if poi_id not in self._pois:
                self._pois[poi_id] = TrackedPOI(
                    poi_id=poi_id,
                    kind=POIKind.FVG,
                    direction=direction,
                    zone_low=fvg.zone_low,
                    zone_high=fvg.zone_high,
                    midpoint=fvg.midpoint,
                    origin_time=fvg.origin_time,
                    origin_tf=tf,
                )
            existing = self._pois[poi_id]
            existing.mitigated = fvg.filled

    def refresh_from_ifvgs(self, ifvgs: list[IFVG], tf: Timeframe) -> None:
        for ifvg in ifvgs:
            poi_id = f"ifvg:{tf.value}:{ifvg.kind.value}:{ifvg.origin_fvg_index}:{ifvg.zone_low:.2f}-{ifvg.zone_high:.2f}"
            direction = (
                SignalDirection.LONG
                if ifvg.kind == IFVGKind.BULLISH_IFVG
                else SignalDirection.SHORT
            )
            if poi_id not in self._pois:
                self._pois[poi_id] = TrackedPOI(
                    poi_id=poi_id,
                    kind=POIKind.IFVG,
                    direction=direction,
                    zone_low=ifvg.zone_low,
                    zone_high=ifvg.zone_high,
                    midpoint=ifvg.midpoint,
                    origin_time=ifvg.origin_time,
                    origin_tf=tf,
                )

    def refresh_from_breakers(self, breakers: list[BreakerBlock], tf: Timeframe) -> None:
        for br in breakers:
            poi_id = f"breaker:{tf.value}:{br.kind.value}:{br.origin_index}:{br.zone_low:.2f}-{br.zone_high:.2f}"
            direction = (
                SignalDirection.LONG
                if br.kind == BreakerKind.BULLISH_BREAKER
                else SignalDirection.SHORT
            )
            if poi_id not in self._pois:
                self._pois[poi_id] = TrackedPOI(
                    poi_id=poi_id,
                    kind=POIKind.BREAKER,
                    direction=direction,
                    zone_low=br.zone_low,
                    zone_high=br.zone_high,
                    midpoint=br.midpoint,
                    origin_time=br.origin_time,
                    origin_tf=tf,
                )

    def prune(self, now_utc: datetime, retention_hours: int = 72) -> None:
        cutoff = now_utc - timedelta(hours=retention_hours)
        stale_ids = [
            pid
            for pid, poi in self._pois.items()
            if poi.mitigated and poi.origin_time < cutoff
        ]
        for pid in stale_ids:
            del self._pois[pid]
        if len(self._pois) > self._max_active:
            sorted_pois = sorted(
                self._pois.values(), key=lambda p: p.origin_time
            )
            for poi in sorted_pois[: len(self._pois) - self._max_active]:
                del self._pois[poi.poi_id]

    def active_pois(self, direction: SignalDirection | None = None) -> list[TrackedPOI]:
        result = [p for p in self._pois.values() if not p.mitigated]
        if direction is not None:
            result = [p for p in result if p.direction == direction]
        return sorted(result, key=lambda p: p.origin_time, reverse=True)

    def check_taps(
        self, current_price: float, now_utc: datetime, direction: SignalDirection | None = None
    ) -> list[TrackedPOI]:
        tapped: list[TrackedPOI] = []
        for poi in self.active_pois(direction):
            if poi.zone_low <= current_price <= poi.zone_high and self._can_fire(poi, now_utc):
                tapped.append(poi)
        return tapped

    def mark_fired(self, poi_id: str, now_utc: datetime) -> None:
        poi = self._pois.get(poi_id)
        if poi is None:
            return
        poi.last_fired_at = now_utc
        poi.fired_count += 1

    def _can_fire(self, poi: TrackedPOI, now_utc: datetime) -> bool:
        if poi.last_fired_at is None:
            return True
        return (now_utc - poi.last_fired_at) >= self._cooldown

    def stats(self) -> dict[str, int]:
        active = sum(1 for p in self._pois.values() if not p.mitigated)
        mitigated = sum(1 for p in self._pois.values() if p.mitigated)
        long_active = sum(
            1
            for p in self._pois.values()
            if not p.mitigated and p.direction == SignalDirection.LONG
        )
        short_active = sum(
            1
            for p in self._pois.values()
            if not p.mitigated and p.direction == SignalDirection.SHORT
        )
        return {
            "total": len(self._pois),
            "active": active,
            "mitigated": mitigated,
            "active_long": long_active,
            "active_short": short_active,
        }

    def nearest_poi(
        self, current_price: float, direction: SignalDirection | None = None
    ) -> tuple[float, TrackedPOI | None]:
        actives = self.active_pois(direction)
        if not actives:
            return float("inf"), None
        nearest = min(actives, key=lambda p: self._distance_to_zone(current_price, p))
        return self._distance_to_zone(current_price, nearest), nearest

    @staticmethod
    def _distance_to_zone(price: float, poi: TrackedPOI) -> float:
        if poi.zone_low <= price <= poi.zone_high:
            return 0.0
        if price < poi.zone_low:
            return poi.zone_low - price
        return price - poi.zone_high

    @staticmethod
    def _ob_id(ob: OrderBlock, tf: Timeframe) -> str:
        return f"ob:{tf.value}:{ob.kind.value}:{ob.origin_index}:{ob.zone_low:.2f}-{ob.zone_high:.2f}"

    @staticmethod
    def _fvg_id(fvg: FVG, tf: Timeframe) -> str:
        return f"fvg:{tf.value}:{fvg.kind.value}:{fvg.origin_index}:{fvg.zone_low:.2f}-{fvg.zone_high:.2f}"
