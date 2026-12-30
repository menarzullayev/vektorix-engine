"""Flatten-now model — FlattenInitiated ≠ FlattenConfirmed (E5 AL-7).

A human "flatten" closes every open position. The dangerous legacy pattern is to
report "Executed / flat" the moment the command is ACCEPTED — before the broker
has actually confirmed the closes. This model makes that impossible: a flatten is
``INITIATED`` when issued and only ``CONFIRMED`` once the residual open-position
count reaches zero (every close broker-confirmed). There is deliberately no
"executed" status — only initiated and confirmed.
"""

from __future__ import annotations

import enum

from vektorix.core.shared_kernel import AccountId, DomainEventType, PendingEvent


class FlattenState(enum.Enum):
    INITIATED = "INITIATED"
    CONFIRMED = "CONFIRMED"


class FlattenRequest:
    """Tracks a flatten until every targeted position is broker-confirmed closed."""

    def __init__(self, account_id: AccountId, target_count: int) -> None:
        if target_count < 0:
            raise ValueError("target_count must be >= 0")
        self._account_id = account_id
        self._target_count = target_count
        self._closed_count = 0
        self._state = FlattenState.CONFIRMED if target_count == 0 else FlattenState.INITIATED
        self._pending: list[PendingEvent] = []
        self._record(DomainEventType.FLATTEN_INITIATED)
        if self._state is FlattenState.CONFIRMED:
            self._record(DomainEventType.FLATTEN_CONFIRMED)

    @property
    def state(self) -> FlattenState:
        return self._state

    @property
    def residual(self) -> int:
        return self._target_count - self._closed_count

    @property
    def is_confirmed(self) -> bool:
        """True ONLY when every targeted position is broker-confirmed closed (AL-7)."""
        return self._state is FlattenState.CONFIRMED

    def mark_one_closed(self) -> None:
        if self._closed_count >= self._target_count:
            return
        self._closed_count += 1
        if self._closed_count == self._target_count:
            self._state = FlattenState.CONFIRMED
            self._record(DomainEventType.FLATTEN_CONFIRMED)

    def _record(self, event_type: DomainEventType) -> None:
        self._pending.append(
            PendingEvent(
                event_type,
                {
                    "account_id": str(self._account_id),
                    "residual": self.residual,
                    "state": self._state.value,
                },
            )
        )

    def pull_pending_events(self) -> list[PendingEvent]:
        events = list(self._pending)
        self._pending.clear()
        return events
