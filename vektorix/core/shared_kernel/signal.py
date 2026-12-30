"""Signal value object.

The immutable trading intent a Strategy Instance emits and the Risk Policy
consumes (``evaluate(signal, account_snapshot, params) -> RiskDecision``). It is
the published language of the strategy↔risk seam. Every Signal carries its
``strategy_instance_id`` so the resulting order/position can be attributed back to
the strategy that produced it (ADR-005) — this is what prevents one strategy from
closing another's position.

The *final* size is set by the Risk Decision (P5); ``requested_size`` here is only
an optional pre-risk hint.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .identifiers import StrategyInstanceId
from .instrument import Instrument
from .price import Price
from .quantity import Quantity
from .side import Side
from .time import Timestamp


@dataclass(frozen=True, slots=True)
class Signal:
    """An immutable BUY/SELL intent emitted by a strategy instance."""

    instrument: Instrument
    side: Side
    strategy_instance_id: StrategyInstanceId
    timestamp: Timestamp
    requested_size: Quantity | None = None
    reference_price: Price | None = None
    sl_price: Decimal | None = None
    tp_price: Decimal | None = None
