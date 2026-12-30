"""AccountRepository — maps the Account aggregate to/from the snapshot store.

Thin, domain-aware mapping over the persistence PORTS (never the SQLite adapter):
``get`` restores an Account from its current-state snapshot (state-based, no
replay); ``save`` writes the new state with the loaded version (optimistic
concurrency → single-writer protection) and materializes the aggregate's pending
audit events into the transactional outbox in the SAME Unit of Work (co-commit,
RR-1). Event ids/timestamps are stamped here via the ClockPort + an id factory, so
the aggregate stays free of clock/uuid coupling.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from vektorix.core.shared_kernel import DomainEvent, EventId
from vektorix.ports.clock import ClockPort
from vektorix.ports.persistence import UnitOfWork

from .account import Account
from .order_intent import OrderIntent


def _uuid_hex() -> str:
    return uuid.uuid4().hex


class AccountRepository:
    """Loads/saves Account aggregates within a Unit of Work."""

    AGGREGATE_TYPE = "Account"

    def __init__(
        self,
        uow: UnitOfWork,
        clock: ClockPort,
        event_id_factory: Callable[[], str] = _uuid_hex,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._new_event_id = event_id_factory

    def get(self, account_id: str) -> Account | None:
        snap = self._uow.snapshots.load(self.AGGREGATE_TYPE, account_id)
        if snap is None:
            return None
        return Account.from_state(snap.state, snap.version)

    def save(self, account: Account) -> None:
        new_version = self._uow.snapshots.save(
            self.AGGREGATE_TYPE,
            str(account.id),
            account.to_state(),
            account.version,
        )
        account.set_version(new_version)
        now = self._clock.now()
        for pending in account.pull_pending_events():
            self._uow.events.add(
                DomainEvent(
                    event_id=EventId(self._new_event_id()),
                    event_type=pending.event_type,
                    occurred_at=now,
                    payload=pending.payload,
                )
            )


class OrderIntentRepository:
    """Loads/saves OrderIntent entities (Account-owned) within a Unit of Work.

    Persisted as its own snapshot type but ALWAYS within the owning Account's
    single-writer Unit of Work (writer_key = account id), so the write-ahead
    SUBMIT_ATTEMPTED marker is durable before order_send (PER-1).
    """

    SNAPSHOT_TYPE = "OrderIntent"

    def __init__(
        self,
        uow: UnitOfWork,
        clock: ClockPort,
        event_id_factory: Callable[[], str] = _uuid_hex,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._new_event_id = event_id_factory

    def get(self, key: str) -> OrderIntent | None:
        snap = self._uow.snapshots.load(self.SNAPSHOT_TYPE, key)
        if snap is None:
            return None
        return OrderIntent.from_state(snap.state, snap.version)

    def list_unresolved(self, account_id: str) -> list[OrderIntent]:
        """Every non-terminal OrderIntent for an account (UNKNOWN/SUBMIT_ATTEMPTED/
        WORKING) — the set reconciliation must resolve against broker truth."""
        out: list[OrderIntent] = []
        for snap in self._uow.snapshots.all(self.SNAPSHOT_TYPE):
            intent = OrderIntent.from_state(snap.state, snap.version)
            if str(intent.account_id) == account_id and not intent.is_terminal:
                out.append(intent)
        return out

    def save(self, intent: OrderIntent) -> None:
        new_version = self._uow.snapshots.save(
            self.SNAPSHOT_TYPE,
            intent.key.value,
            intent.to_state(),
            intent.version,
        )
        intent.set_version(new_version)
        now = self._clock.now()
        for pending in intent.pull_pending_events():
            self._uow.events.add(
                DomainEvent(
                    event_id=EventId(self._new_event_id()),
                    event_type=pending.event_type,
                    occurred_at=now,
                    payload=pending.payload,
                )
            )
