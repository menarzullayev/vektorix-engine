"""Domain Event contract (audit / integration only).

Per ADR-003, Domain Events are an **audit + integration** record — they are
EMIT-ONLY and are NEVER a source of truth and NEVER replayed to rebuild aggregate
state (no event sourcing). The truth is the broker plus the current persisted
state; events are a side-record. Consequently:

* a :class:`DomainEvent` is an immutable envelope of plain serializable data —
  it carries NO live aggregate handles (preserving the ADR-002 seam);
* there is deliberately no ``apply(event)`` / ``replay`` / ``fold`` API anywhere
  in the codebase (the arch-fitness suite enforces this).

``DomainEventType`` is the frozen catalog from the implementation plan's event
catalog (15_IMPLEMENTATION_PLAN, Track A), including the circuit-transition events
(MT-8) that make a silently-tripped risk circuit visible.
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from types import MappingProxyType

from .errors import ContractError
from .identifiers import CorrelationId, EventId
from .time import Timestamp

#: JSON-ish primitive leaf types allowed inside an event payload (no live handles).
_PRIMITIVES = (str, int, float, bool, Decimal, type(None))


class DomainEventType(enum.Enum):
    """The audit/integration event catalog (ADR-003, 15_IMPLEMENTATION_PLAN)."""

    # Signal
    SIGNAL_GENERATED = "SignalGenerated"
    SIGNAL_REJECTED = "SignalRejected"
    # Order / execution
    ORDER_SUBMITTED = "OrderSubmitted"
    ORDER_FILLED = "OrderFilled"
    ORDER_PARTIALLY_FILLED = "OrderPartiallyFilled"
    ORDER_REJECTED = "OrderRejected"
    ORDER_UNKNOWN = "OrderUnknown"
    ORDER_RECOVERED = "OrderRecovered"
    # Close / flatten (E1 3b / E5 AL-7)
    CLOSE_SUBMITTED = "CloseSubmitted"
    CLOSE_UNKNOWN = "CloseUnknown"
    CLOSED = "Closed"
    FLATTEN_INITIATED = "FlattenInitiated"
    FLATTEN_CONFIRMED = "FlattenConfirmed"
    # Position
    POSITION_OPENED = "PositionOpened"
    POSITION_CLOSED = "PositionClosed"
    # Risk decision
    RISK_APPROVED = "RiskApproved"
    RISK_CONDITIONAL = "RiskConditional"
    RISK_REJECTED = "RiskRejected"
    RISK_HALTED = "RiskHalted"
    # Risk circuits (MT-8 — make silent circuits visible)
    DAILY_LOSS_CIRCUIT_OPENED = "DailyLossCircuitOpened"
    DAILY_LOSS_CIRCUIT_CLOSED = "DailyLossCircuitClosed"
    DRAWDOWN_CIRCUIT_OPENED = "DrawdownCircuitOpened"
    DRAWDOWN_CIRCUIT_CLOSED = "DrawdownCircuitClosed"
    DRAWDOWN_CIRCUIT_REARMED = "DrawdownCircuitRearmed"
    # Connection / reconciliation
    CONNECTION_LOST = "ConnectionLost"
    CONNECTION_DEGRADED = "ConnectionDegraded"
    CONNECTION_RESTORED = "ConnectionRestored"
    RECONCILIATION_ANOMALY = "ReconciliationAnomaly"
    # Lifecycle
    STRATEGY_STATE_CHANGED = "StrategyStateChanged"
    RUN_RESULT_SEALED = "RunResultSealed"
    # Human override
    KILL_SWITCH_TOGGLED = "KillSwitchToggled"
    HUMAN_OVERRIDE = "HumanOverride"


def _validate_payload(payload: Mapping[str, object]) -> None:
    for key, value in payload.items():
        if not isinstance(key, str):
            raise ContractError(f"DomainEvent payload keys must be str, got {type(key).__name__}")
        if not isinstance(value, _PRIMITIVES):
            raise ContractError(
                f"DomainEvent payload value for {key!r} must be a primitive "
                f"(str/int/float/bool/Decimal/None), got {type(value).__name__} — "
                "events carry plain data only, never live aggregate handles (ADR-002/003)"
            )


@dataclass(frozen=True, slots=True)
class DomainEvent:
    """An immutable audit/integration event envelope (never replayed for truth)."""

    event_id: EventId
    event_type: DomainEventType
    occurred_at: Timestamp
    payload: Mapping[str, object] = field(default_factory=dict)
    correlation_id: CorrelationId | None = None

    def __post_init__(self) -> None:
        _validate_payload(self.payload)
        # Freeze the payload so the "immutable envelope" guarantee actually holds.
        object.__setattr__(self, "payload", MappingProxyType(dict(self.payload)))


@dataclass(frozen=True, slots=True)
class PendingEvent:
    """An audit event an aggregate wants emitted, materialized by its repository.

    Aggregates record these (type + plain payload) on state changes; the
    repository stamps each with an EventId + occurred_at (via the ClockPort) and
    co-commits it to the outbox. This keeps the aggregate free of clock/uuid
    coupling and keeps events as audit data, never event-sourcing input.
    """

    event_type: DomainEventType
    payload: Mapping[str, object]
