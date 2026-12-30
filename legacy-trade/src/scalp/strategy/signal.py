from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class SignalDirection(str, Enum):
    LONG = "long"
    SHORT = "short"


class SignalTier(str, Enum):
    DIAMOND = "diamond"
    GOLD = "gold"
    SILVER = "silver"
    BRONZE = "bronze"


@dataclass(slots=True)
class Signal:
    signal_id: str
    timestamp: datetime
    symbol: str
    direction: SignalDirection
    entry_price: float
    sl_price: float
    tp_prices: list[float]
    tier: SignalTier
    confluence_score: int
    confluence_max: int
    confluence_breakdown: dict[str, int] = field(default_factory=dict)
    setup_type: str = ""
    reason: str = ""
    htf_bias: str = ""
    killzone: str | None = None
    in_silver_bullet: bool = False
    poi_low: float = 0.0
    poi_high: float = 0.0
    poi_midpoint: float = 0.0
    use_limit_entry: bool = False
    nested_m5_refined: bool = False
    nested_m1_mss: bool = False
    notes: dict[str, str] = field(default_factory=dict)

    @staticmethod
    def make_id() -> str:
        return uuid.uuid4().hex[:12]

    @property
    def risk_distance(self) -> float:
        return abs(self.entry_price - self.sl_price)

    @property
    def reward_distances(self) -> list[float]:
        return [abs(tp - self.entry_price) for tp in self.tp_prices]
