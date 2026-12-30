"""Shared Kernel: immutable value objects shared across Strategy and Capital (ADR-002).

This package holds ONLY pure, immutable value objects and their errors — no
behaviour, no I/O, no aggregates. It is the common language both Core modules and
the ports speak. Everything here is a frozen dataclass / enum that validates its
own invariants at construction.
"""

from __future__ import annotations

from .account_snapshot import AccountSnapshot
from .connection import ConnectionState
from .errors import ContractError, CurrencyMismatchError
from .events import DomainEvent, DomainEventType, PendingEvent
from .idempotency import MAX_COMMENT_TAG_LEN, IdempotencyKey, IdempotencyTag
from .identifiers import (
    AccountId,
    BrokerDealId,
    BrokerOrderId,
    BrokerPositionId,
    CorrelationId,
    EventId,
    OrderIntentId,
    ProviderId,
    StrategyInstanceId,
    TenantId,
)
from .instrument import Instrument
from .money import Currency, Money
from .price import Price
from .quantity import Quantity
from .side import Side
from .signal import Signal
from .time import Duration, Timestamp

__all__ = [
    "MAX_COMMENT_TAG_LEN",
    "AccountId",
    "AccountSnapshot",
    "BrokerDealId",
    "BrokerOrderId",
    "BrokerPositionId",
    "ConnectionState",
    "ContractError",
    "CorrelationId",
    "Currency",
    "CurrencyMismatchError",
    "DomainEvent",
    "DomainEventType",
    "Duration",
    "EventId",
    "IdempotencyKey",
    "IdempotencyTag",
    "Instrument",
    "Money",
    "OrderIntentId",
    "PendingEvent",
    "Price",
    "ProviderId",
    "Quantity",
    "Side",
    "Signal",
    "StrategyInstanceId",
    "TenantId",
    "Timestamp",
]
