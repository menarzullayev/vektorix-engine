"""LocalPosition — the Account's reconciled projection of a broker position.

Broker = source of truth; this is the *reconciled projection* (ADR-003/ADR-004). It
is only authoritative while the Account is CONNECTED (I-010); when the broker is
unreachable, the projection is stale and must NOT be acted on as if flat (I-011).
Each carries ``strategy_instance_id`` for per-strategy attribution (ADR-005) — None
when a discovered position could not be linked to a known intent (UNLINKED).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from vektorix.core.shared_kernel import (
    BrokerPositionId,
    IdempotencyKey,
    Price,
    Quantity,
    Side,
    StrategyInstanceId,
)


@dataclass(frozen=True, slots=True)
class LocalPosition:
    position_id: BrokerPositionId
    symbol: str
    side: Side
    volume: Quantity
    entry_price: Price
    strategy_instance_id: StrategyInstanceId | None = None
    client_key: IdempotencyKey | None = None

    def to_state(self) -> Mapping[str, object]:
        return {
            "position_id": str(self.position_id),
            "symbol": self.symbol,
            "side": self.side.value,
            "volume": self.volume.value,
            "entry_price": self.entry_price.value,
            "strategy_instance_id": (
                None if self.strategy_instance_id is None else str(self.strategy_instance_id)
            ),
            "client_key": None if self.client_key is None else self.client_key.value,
        }

    @classmethod
    def from_state(cls, state: Mapping[str, object]) -> LocalPosition:
        vol = state["volume"]
        entry = state["entry_price"]
        assert isinstance(vol, Decimal)
        assert isinstance(entry, Decimal)
        sid = state.get("strategy_instance_id")
        ck = state.get("client_key")
        return cls(
            position_id=BrokerPositionId(str(state["position_id"])),
            symbol=str(state["symbol"]),
            side=Side(str(state["side"])),
            volume=Quantity(vol),
            entry_price=Price(entry),
            strategy_instance_id=None if sid is None else StrategyInstanceId(str(sid)),
            client_key=None if ck is None else IdempotencyKey(str(ck)),
        )
