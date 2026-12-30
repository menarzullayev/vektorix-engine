from __future__ import annotations

from scalp.config.models import SymbolSpec, SymbolsConfig
from scalp.core.exceptions import SymbolNotFoundError


class SymbolResolver:
    def __init__(self, cfg: SymbolsConfig, broker_name: str) -> None:
        if broker_name not in cfg.brokers:
            raise SymbolNotFoundError(
                f"Broker '{broker_name}' not configured in symbols.yaml. "
                f"Available: {list(cfg.brokers.keys())}"
            )
        self._broker_name = broker_name
        self._map = cfg.brokers[broker_name]

    @property
    def broker_name(self) -> str:
        return self._broker_name

    def resolve(self, logical: str) -> SymbolSpec:
        key = logical.lower()
        attr = getattr(self._map, key, None)
        if attr is None:
            raise SymbolNotFoundError(
                f"Logical symbol '{logical}' not mapped for broker '{self._broker_name}'"
            )
        return attr

    def broker_symbol(self, logical: str) -> str:
        return self.resolve(logical).broker_symbol

    def points_per_dollar(self, logical: str) -> float:
        spec = self.resolve(logical)
        return 1.0 / spec.point

    def usd_to_points(self, logical: str, usd: float) -> int:
        return int(round(usd * self.points_per_dollar(logical)))

    def points_to_usd(self, logical: str, points: int) -> float:
        spec = self.resolve(logical)
        return points * spec.point

    def round_price(self, logical: str, price: float) -> float:
        spec = self.resolve(logical)
        return round(price, spec.digits)

    def round_lot(self, logical: str, lot: float) -> float:
        spec = self.resolve(logical)
        step = spec.lot_step
        steps = round(lot / step)
        rounded = round(steps * step, 8)
        return max(spec.min_lot, min(spec.max_lot, rounded))
