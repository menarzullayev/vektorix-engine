"""StrategyRepository — maps the StrategyInstance aggregate to/from the snapshot store.

Same state-based pattern as AccountRepository: optimistic-versioned save +
co-commit of the aggregate's pending audit events to the outbox (RR-1). Depends
only on the persistence/clock PORTS, never the SQLite adapter.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from vektorix.core.shared_kernel import DomainEvent, EventId
from vektorix.ports.clock import ClockPort
from vektorix.ports.persistence import UnitOfWork

from .strategy_instance import StrategyInstance


def _uuid_hex() -> str:
    return uuid.uuid4().hex


class StrategyRepository:
    """Loads/saves StrategyInstance aggregates within a Unit of Work."""

    AGGREGATE_TYPE = "StrategyInstance"

    def __init__(
        self,
        uow: UnitOfWork,
        clock: ClockPort,
        event_id_factory: Callable[[], str] = _uuid_hex,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._new_event_id = event_id_factory

    def get(self, instance_id: str) -> StrategyInstance | None:
        snap = self._uow.snapshots.load(self.AGGREGATE_TYPE, instance_id)
        if snap is None:
            return None
        return StrategyInstance.from_state(snap.state, snap.version)

    def save(self, instance: StrategyInstance) -> None:
        new_version = self._uow.snapshots.save(
            self.AGGREGATE_TYPE,
            str(instance.id),
            instance.to_state(),
            instance.version,
        )
        instance.set_version(new_version)
        now = self._clock.now()
        for pending in instance.pull_pending_events():
            self._uow.events.add(
                DomainEvent(
                    event_id=EventId(self._new_event_id()),
                    event_type=pending.event_type,
                    occurred_at=now,
                    payload=pending.payload,
                )
            )
