"""OrderIntent — Account-owned Entity (ADR-004), identity = idempotency key.

The OrderIntent is local-authoritative for the *intent* to trade until the broker
reconciles it. Its 9-state machine encodes the hard-won execution truths:

* **write-ahead** (OL-1', PER-1): the intent is committed in ``SUBMIT_ATTEMPTED``
  BEFORE ``order_send``, so a crash mid-submit still leaves a durable record that
  reconciliation can resolve.
* **UNKNOWN blocks resubmit** (ADR-004): a lost ack does NOT trigger a resend —
  resubmitting could double-execute. UNKNOWN is resolved only by reconciliation.
* **duplicate fill → FILLED_DEDUPED** (ADR-007): a non-idempotent broker can map
  one key to N real fills; the DiscoveredTickets VO records them, one is kept
  deterministically and the rest are flattened.

It is an Entity, NOT an Aggregate Root (it lives under the Account, persisted in
the same single-writer Unit of Work). It carries ``strategy_instance_id`` so the
fill is attributed to its strategy (ADR-005).
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass

from vektorix.core.shared_kernel import (
    AccountId,
    BrokerDealId,
    BrokerOrderId,
    BrokerPositionId,
    DomainEventType,
    IdempotencyKey,
    PendingEvent,
    StrategyInstanceId,
)
from vektorix.ports.broker import SubmitOutcome, SubmitResult

from .errors import CapitalError


class OrderLifecycleState(enum.Enum):
    APPROVED = "APPROVED"
    SUBMIT_ATTEMPTED = "SUBMIT_ATTEMPTED"
    WORKING = "WORKING"
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    REJECTED = "REJECTED"
    UNKNOWN = "UNKNOWN"
    EXPIRED = "EXPIRED"
    FILLED_DEDUPED = "FILLED_DEDUPED"


_TERMINAL = frozenset(
    {
        OrderLifecycleState.FILLED,
        OrderLifecycleState.REJECTED,
        OrderLifecycleState.EXPIRED,
        OrderLifecycleState.FILLED_DEDUPED,
    }
)


class OrderIntentError(CapitalError):
    """Raised on an illegal OrderIntent transition (e.g. resubmit while UNKNOWN)."""


@dataclass(frozen=True, slots=True)
class DiscoveredTickets:
    """The N broker tickets found under ONE idempotency key (ADR-007).

    Selection is deterministic: the first ticket (earliest) is kept; the remainder
    are flattened. This makes duplicate-fill remediation reproducible.
    """

    tickets: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.tickets:
            raise ValueError("DiscoveredTickets must contain at least one ticket")

    @property
    def kept(self) -> str:
        return self.tickets[0]

    @property
    def to_flatten(self) -> tuple[str, ...]:
        return self.tickets[1:]


class OrderIntent:
    """An Account-owned order intent with the ADR-004/007 lifecycle."""

    def __init__(
        self,
        *,
        key: IdempotencyKey,
        account_id: AccountId,
        strategy_instance_id: StrategyInstanceId,
        state: OrderLifecycleState = OrderLifecycleState.APPROVED,
        order_ticket: BrokerOrderId | None = None,
        deal_ticket: BrokerDealId | None = None,
        position_id: BrokerPositionId | None = None,
        discovered: DiscoveredTickets | None = None,
        version: int = 0,
    ) -> None:
        self._key = key
        self._account_id = account_id
        self._strategy_instance_id = strategy_instance_id
        self._state = state
        self._order_ticket = order_ticket
        self._deal_ticket = deal_ticket
        self._position_id = position_id
        self._discovered = discovered
        self._version = version
        self._pending: list[PendingEvent] = []

    @classmethod
    def create(
        cls, key: IdempotencyKey, account_id: AccountId, strategy_instance_id: StrategyInstanceId
    ) -> OrderIntent:
        return cls(key=key, account_id=account_id, strategy_instance_id=strategy_instance_id)

    # ── read accessors ──────────────────────────────────────────────────────
    @property
    def key(self) -> IdempotencyKey:
        return self._key

    @property
    def account_id(self) -> AccountId:
        return self._account_id

    @property
    def strategy_instance_id(self) -> StrategyInstanceId:
        return self._strategy_instance_id

    @property
    def state(self) -> OrderLifecycleState:
        return self._state

    @property
    def position_id(self) -> BrokerPositionId | None:
        return self._position_id

    @property
    def version(self) -> int:
        return self._version

    @property
    def is_terminal(self) -> bool:
        return self._state in _TERMINAL

    @property
    def blocks_resubmit(self) -> bool:
        """UNKNOWN must NOT be resubmitted — reconciliation resolves it (ADR-004)."""
        return self._state is OrderLifecycleState.UNKNOWN

    # ── write-ahead ─────────────────────────────────────────────────────────
    def mark_submit_attempted(self) -> None:
        """OL-1': durable marker written + committed BEFORE order_send."""
        if self._state is not OrderLifecycleState.APPROVED:
            raise OrderIntentError(f"cannot attempt submit from {self._state.value}")
        self._state = OrderLifecycleState.SUBMIT_ATTEMPTED
        self._emit(DomainEventType.ORDER_SUBMITTED)

    # ── apply the broker's submit result ────────────────────────────────────
    def apply_submit_result(self, result: SubmitResult) -> None:
        if self._state is not OrderLifecycleState.SUBMIT_ATTEMPTED:
            raise OrderIntentError(f"cannot apply a submit result from {self._state.value}")
        outcome = result.outcome
        if outcome is SubmitOutcome.ACCEPTED:
            self._order_ticket = result.order_ticket
            self._deal_ticket = result.deal_ticket
            self._position_id = result.position_id
            if result.deal_ticket is not None:
                self._state = OrderLifecycleState.FILLED
                self._emit(DomainEventType.ORDER_FILLED)
            else:
                self._state = OrderLifecycleState.WORKING
        elif outcome is SubmitOutcome.PARTIALLY_FILLED:
            self._order_ticket = result.order_ticket
            self._position_id = result.position_id
            self._state = OrderLifecycleState.PARTIALLY_FILLED
            self._emit(DomainEventType.ORDER_PARTIALLY_FILLED)
        elif outcome is SubmitOutcome.REJECTED:
            self._state = OrderLifecycleState.REJECTED
            self._emit(DomainEventType.ORDER_REJECTED)
        else:  # UNKNOWN — never assume; reconciliation will resolve it
            self._state = OrderLifecycleState.UNKNOWN
            self._emit(DomainEventType.ORDER_UNKNOWN)

    # ── reconciliation resolution (P8) ──────────────────────────────────────
    def mark_unknown_for_recovery(self) -> None:
        """A crash left this in SUBMIT_ATTEMPTED/WORKING with no result — we do NOT
        know if it executed, so it becomes UNKNOWN for reconciliation to resolve."""
        if self._state not in (
            OrderLifecycleState.SUBMIT_ATTEMPTED,
            OrderLifecycleState.WORKING,
        ):
            raise OrderIntentError(f"cannot recover-to-UNKNOWN from {self._state.value}")
        self._state = OrderLifecycleState.UNKNOWN
        self._emit(DomainEventType.ORDER_UNKNOWN)

    def resolve_filled(
        self,
        *,
        order_ticket: BrokerOrderId | None = None,
        deal_ticket: BrokerDealId | None = None,
        position_id: BrokerPositionId | None = None,
    ) -> None:
        """UNKNOWN → FILLED: the broker DID execute it (history found the fill)."""
        if self._state is not OrderLifecycleState.UNKNOWN:
            raise OrderIntentError(f"resolve_filled only from UNKNOWN, not {self._state.value}")
        self._order_ticket = order_ticket or self._order_ticket
        self._deal_ticket = deal_ticket or self._deal_ticket
        self._position_id = position_id or self._position_id
        self._state = OrderLifecycleState.FILLED
        self._emit(DomainEventType.ORDER_RECOVERED)

    def resolve_expired(self) -> None:
        """UNKNOWN → EXPIRED: the broker never executed it (no trace in the window)."""
        if self._state is not OrderLifecycleState.UNKNOWN:
            raise OrderIntentError(f"resolve_expired only from UNKNOWN, not {self._state.value}")
        self._state = OrderLifecycleState.EXPIRED
        self._emit(DomainEventType.ORDER_RECOVERED)

    def resolve_duplicate(self, discovered: DiscoveredTickets) -> None:
        """One key → N fills (ADR-007): keep one deterministically, flatten the rest."""
        if self._state not in (
            OrderLifecycleState.UNKNOWN,
            OrderLifecycleState.WORKING,
            OrderLifecycleState.FILLED,
        ):
            raise OrderIntentError(f"resolve_duplicate not valid from {self._state.value}")
        self._discovered = discovered
        self._state = OrderLifecycleState.FILLED_DEDUPED
        self._emit(DomainEventType.ORDER_FILLED)

    @property
    def discovered(self) -> DiscoveredTickets | None:
        return self._discovered

    # ── events / version ────────────────────────────────────────────────────
    def _emit(self, event_type: DomainEventType) -> None:
        self._pending.append(
            PendingEvent(
                event_type,
                {
                    "client_key": self._key.value,
                    "account_id": str(self._account_id),
                    "strategy_instance_id": str(self._strategy_instance_id),
                    "state": self._state.value,
                },
            )
        )

    def pull_pending_events(self) -> list[PendingEvent]:
        events = list(self._pending)
        self._pending.clear()
        return events

    def set_version(self, version: int) -> None:
        self._version = version

    # ── serialization (state-based) ─────────────────────────────────────────
    def to_state(self) -> Mapping[str, object]:
        return {
            "key": self._key.value,
            "account_id": str(self._account_id),
            "strategy_instance_id": str(self._strategy_instance_id),
            "state": self._state.value,
            "order_ticket": None if self._order_ticket is None else str(self._order_ticket),
            "deal_ticket": None if self._deal_ticket is None else str(self._deal_ticket),
            "position_id": None if self._position_id is None else str(self._position_id),
            "discovered": None if self._discovered is None else list(self._discovered.tickets),
        }

    @classmethod
    def from_state(cls, state: Mapping[str, object], version: int) -> OrderIntent:
        raw_disc = state.get("discovered")
        discovered = None
        if isinstance(raw_disc, list) and raw_disc:
            discovered = DiscoveredTickets(tuple(str(t) for t in raw_disc))
        ot = state.get("order_ticket")
        dt = state.get("deal_ticket")
        pid = state.get("position_id")
        return cls(
            key=IdempotencyKey(str(state["key"])),
            account_id=AccountId(str(state["account_id"])),
            strategy_instance_id=StrategyInstanceId(str(state["strategy_instance_id"])),
            state=OrderLifecycleState(str(state["state"])),
            order_ticket=None if ot is None else BrokerOrderId(str(ot)),
            deal_ticket=None if dt is None else BrokerDealId(str(dt)),
            position_id=None if pid is None else BrokerPositionId(str(pid)),
            discovered=discovered,
            version=version,
        )
