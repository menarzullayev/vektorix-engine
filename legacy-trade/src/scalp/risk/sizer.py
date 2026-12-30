from __future__ import annotations

from dataclasses import dataclass

from scalp.brokers.symbols import SymbolResolver


@dataclass(frozen=True, slots=True)
class SizingResult:
    lot_size: float
    risk_usd: float
    sl_points: int
    point_value_per_lot: float


class PositionSizer:
    def __init__(self, resolver: SymbolResolver) -> None:
        self._resolver = resolver

    def size(
        self,
        equity_usd: float,
        risk_pct: float,
        entry_price: float,
        sl_price: float,
        logical_symbol: str = "xauusd",
    ) -> SizingResult:
        spec = self._resolver.resolve(logical_symbol)
        risk_usd = equity_usd * risk_pct
        sl_distance_price = abs(entry_price - sl_price)
        sl_points = int(round(sl_distance_price / spec.point))
        if sl_points <= 0:
            return SizingResult(
                lot_size=spec.min_lot,
                risk_usd=0.0,
                sl_points=0,
                point_value_per_lot=spec.tick_value_usd,
            )
        cost_per_lot = sl_points * spec.tick_value_usd
        raw_lots = risk_usd / cost_per_lot if cost_per_lot > 0 else spec.min_lot
        lots = self._resolver.round_lot(logical_symbol, raw_lots)
        return SizingResult(
            lot_size=lots,
            risk_usd=lots * cost_per_lot,
            sl_points=sl_points,
            point_value_per_lot=spec.tick_value_usd,
        )
