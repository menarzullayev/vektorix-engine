"""Ports: interfaces the Core defines and adapters implement (hexagonal boundary).

A port is an interface (``Protocol``) plus the broker-neutral read models and
result taxonomies it speaks. Adapters live in ``vektorix.adapters`` and implement
these; the Core never imports adapters (enforced by the arch-fitness suite).
"""

from __future__ import annotations

from .broker import (
    AccountState,
    BrokerDeal,
    BrokerOrder,
    BrokerOrderState,
    BrokerPort,
    BrokerPosition,
    BrokerReadResult,
    BrokerUnreachableError,
    CheckResult,
    FillingMode,
    OrderRequest,
    OrderType,
    RejectReason,
    ServerTimeWindow,
    SubmitOutcome,
    SubmitResult,
    SymbolSpec,
    TimeInForce,
    UnknownReason,
)
from .clock import ClockPort
from .connection import ConnectionResult, Reachability
from .market_data import Bar, MarketDataPort, Tick, Timeframe, TimeRange
from .notification import NotificationPort

__all__ = [
    "AccountState",
    "Bar",
    "BrokerDeal",
    "BrokerOrder",
    "BrokerOrderState",
    "BrokerPort",
    "BrokerPosition",
    "BrokerReadResult",
    "BrokerUnreachableError",
    "CheckResult",
    "ClockPort",
    "ConnectionResult",
    "FillingMode",
    "MarketDataPort",
    "NotificationPort",
    "OrderRequest",
    "OrderType",
    "Reachability",
    "RejectReason",
    "ServerTimeWindow",
    "SubmitOutcome",
    "SubmitResult",
    "SymbolSpec",
    "Tick",
    "TimeInForce",
    "TimeRange",
    "Timeframe",
    "UnknownReason",
]
