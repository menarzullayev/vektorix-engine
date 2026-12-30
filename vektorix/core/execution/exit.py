"""Exit / close order lifecycle (E1 Story 3b) — the reversal-safe close machine.

Closing a position has INVERTED failure semantics from opening one: an entry
resend is a duplicate (bad — extra exposure), but an exit resend after a lost ack
can REVERSE the position (open the opposite side — a capital disaster). So the
exit machine has its own idempotency and recovery:

* **Ticket-bound key** (EX-1): the exit key is derived deterministically from the
  target broker ticket, not from an intent id.
* **CLOSE_UNKNOWN blocks resend** (EX-1): after a lost ack the only safe move is to
  ask the broker; resubmit is forbidden until history confirms the position is
  STILL OPEN (EX-3).
* **No reversal** (EX-2): a close never becomes a new-position open. If the target
  ticket is gone, the close is abandoned (ANOMALY → human), never reissued.
"""

from __future__ import annotations

import enum

from vektorix.core.shared_kernel import (
    BrokerPositionId,
    DomainEventType,
    IdempotencyKey,
    PendingEvent,
    Quantity,
    Side,
    StrategyInstanceId,
)

from .errors import ExitResubmitBlocked, ReversalGuardError


class ExitOrderState(enum.Enum):
    CLOSE_APPROVED = "CLOSE_APPROVED"
    CLOSE_SUBMITTING = "CLOSE_SUBMITTING"
    CLOSED = "CLOSED"
    CLOSE_UNKNOWN = "CLOSE_UNKNOWN"
    POSITION_STILL_OPEN = "POSITION_STILL_OPEN"
    CLOSE_PARTIAL = "CLOSE_PARTIAL"


_ALLOWED: dict[ExitOrderState, frozenset[ExitOrderState]] = {
    ExitOrderState.CLOSE_APPROVED: frozenset({ExitOrderState.CLOSE_SUBMITTING}),
    ExitOrderState.CLOSE_SUBMITTING: frozenset(
        {ExitOrderState.CLOSED, ExitOrderState.CLOSE_UNKNOWN}
    ),
    ExitOrderState.CLOSE_UNKNOWN: frozenset(
        {ExitOrderState.CLOSED, ExitOrderState.POSITION_STILL_OPEN, ExitOrderState.CLOSE_PARTIAL}
    ),
    ExitOrderState.POSITION_STILL_OPEN: frozenset({ExitOrderState.CLOSE_SUBMITTING}),
    ExitOrderState.CLOSE_PARTIAL: frozenset({ExitOrderState.CLOSE_SUBMITTING}),
    ExitOrderState.CLOSED: frozenset(),
}


def exit_key_for(target_ticket: BrokerPositionId) -> IdempotencyKey:
    """The deterministic, ticket-bound exit idempotency key (EX-1)."""
    return IdempotencyKey(f"exit-{target_ticket}")


class ExitOrder:
    """The close lifecycle for ONE position, with the reversal guard built in."""

    def __init__(
        self,
        *,
        target_ticket: BrokerPositionId,
        position_side: Side,
        strategy_instance_id: StrategyInstanceId,
        state: ExitOrderState = ExitOrderState.CLOSE_APPROVED,
        remaining: Quantity | None = None,
    ) -> None:
        self._target_ticket = target_ticket
        self._position_side = position_side
        self._strategy_instance_id = strategy_instance_id
        self._state = state
        self._remaining = remaining
        self._exit_key = exit_key_for(target_ticket)
        self._pending: list[PendingEvent] = []

    @property
    def state(self) -> ExitOrderState:
        return self._state

    @property
    def exit_key(self) -> IdempotencyKey:
        return self._exit_key

    @property
    def exit_side(self) -> Side:
        """A close trades the OPPOSITE side of the position (reversal-aware)."""
        return self._position_side.opposite

    @property
    def can_resubmit(self) -> bool:
        """Resend is only safe once the broker has confirmed the position is open."""
        return self._state in (ExitOrderState.POSITION_STILL_OPEN, ExitOrderState.CLOSE_PARTIAL)

    def _to(self, target: ExitOrderState, event: DomainEventType | None = None) -> None:
        if target not in _ALLOWED.get(self._state, frozenset()):
            raise ExitResubmitBlocked(f"{self._state.value} → {target.value} is not allowed")
        self._state = target
        if event is not None:
            self._record(event)

    # ── submit / resubmit (reversal guard) ──────────────────────────────────
    def submit(self) -> None:
        if self._state is ExitOrderState.CLOSE_UNKNOWN:
            raise ExitResubmitBlocked(
                "cannot resend while CLOSE_UNKNOWN — a resend here risks REVERSAL (EX-1); "
                "resolve via broker history first"
            )
        if self._state in (ExitOrderState.POSITION_STILL_OPEN, ExitOrderState.CLOSE_PARTIAL):
            # history-confirmed open → safe to resubmit (EX-3)
            pass
        self._to(ExitOrderState.CLOSE_SUBMITTING, DomainEventType.CLOSE_SUBMITTED)

    def mark_closed(self) -> None:
        self._to(ExitOrderState.CLOSED, DomainEventType.CLOSED)

    def mark_unknown(self) -> None:
        self._to(ExitOrderState.CLOSE_UNKNOWN, DomainEventType.CLOSE_UNKNOWN)

    # ── history resolution (from CLOSE_UNKNOWN, in RECONCILING) ──────────────
    def resolve_closed(self) -> None:
        """History shows a close deal → CLOSED (confirmed)."""
        self._to(ExitOrderState.CLOSED, DomainEventType.CLOSED)

    def resolve_still_open(self) -> None:
        """History shows the position is still open → resubmit is now allowed (EX-3)."""
        self._to(ExitOrderState.POSITION_STILL_OPEN)

    def resolve_partial(self, remaining: Quantity) -> None:
        """History shows a partial close → close the remainder."""
        self._to(ExitOrderState.CLOSE_PARTIAL)
        self._remaining = remaining

    def resolve_anomaly(self) -> None:
        """Target ticket is GONE entirely — never reissue a close as a new order (EX-2)."""
        raise ReversalGuardError(
            f"target ticket {self._target_ticket} not found — close abandoned, "
            "no new order issued (EX-2); human alert"
        )

    # ── events ──────────────────────────────────────────────────────────────
    def _record(self, event_type: DomainEventType) -> None:
        self._pending.append(
            PendingEvent(
                event_type,
                {
                    "target_ticket": str(self._target_ticket),
                    "strategy_instance_id": str(self._strategy_instance_id),
                    "state": self._state.value,
                },
            )
        )

    def pull_pending_events(self) -> list[PendingEvent]:
        events = list(self._pending)
        self._pending.clear()
        return events
