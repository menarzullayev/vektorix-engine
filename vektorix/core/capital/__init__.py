"""CAPITAL module: the Account Aggregate Root and its parts.

Account (= a Broker Account) owns capital scalars (balance/equity/margin), the
ConnectionState trust machine (E1), and the exposure ledger (E3). Broker = source
of truth; the Account holds the reconciled projection plus durable
local-authoritative state. State-based (ADR-003); persisted via the snapshot store.
OrderIntent / Position projection arrive with Execution (P7) and Reconciliation (P8).
"""

from __future__ import annotations

from vektorix.core.shared_kernel import PendingEvent

from .account import Account
from .errors import (
    CapitalError,
    ConnectionNotReady,
    ExposureCapExceeded,
    InvalidConnectionTransition,
    UnknownExposureReservation,
)
from .exposure import ExposureEntry, ExposureLedger, ExposureState
from .order_intent import (
    DiscoveredTickets,
    OrderIntent,
    OrderIntentError,
    OrderLifecycleState,
)
from .positions import LocalPosition
from .repository import AccountRepository, OrderIntentRepository

__all__ = [
    "Account",
    "AccountRepository",
    "CapitalError",
    "ConnectionNotReady",
    "DiscoveredTickets",
    "ExposureCapExceeded",
    "ExposureEntry",
    "ExposureLedger",
    "ExposureState",
    "InvalidConnectionTransition",
    "LocalPosition",
    "OrderIntent",
    "OrderIntentError",
    "OrderIntentRepository",
    "OrderLifecycleState",
    "PendingEvent",
    "UnknownExposureReservation",
]
