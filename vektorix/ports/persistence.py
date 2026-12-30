"""Persistence ports — the state-based storage substrate the Core depends on.

ADR-008 (additive infra) realized as interfaces:

* **State-snapshot, NOT event sourcing** — an aggregate persists its *current
  state* as one row, versioned by an optimistic counter. Recovery reads that row;
  it is NEVER rebuilt from an event log (ADR-003). The :class:`Snapshot` carries a
  primitive ``state`` mapping plus a ``version``.
* **Transactional outbox** — domain events are appended in the SAME transaction as
  the state change (co-commit, RR-1), then relayed at-least-once to Monitoring.
  The outbox is audit/integration only; it is never read back to reconstruct an
  aggregate.
* **Optimistic concurrency** — a stale write (``expected_version`` mismatch) raises
  :class:`ConcurrencyError`; combined with single-writer-per-Account this gives
  duplicate/stale-command protection (RR-3/RR-4).
* **Single-writer Unit of Work** — a :class:`UnitOfWork` is one atomic transaction
  boundary scoped to a writer key (e.g. an Account id); commit flushes state +
  events together, rollback discards both (no partial transition, RR-1/PER-5).

The Core depends only on these Protocols; the SQLite implementation lives in
``vektorix.adapters.persistence`` (Postgres is an interface-compatible swap).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Protocol, runtime_checkable

from vektorix.core.shared_kernel import DomainEvent

#: An aggregate's serialized state — a JSON-able primitive mapping. Decimal and
#: datetime values are tagged by the serialization codec, so callers may place
#: Decimal/Timestamp-derived primitives here.
AggregateState = Mapping[str, object]


class PersistenceError(Exception):
    """Base class for persistence-layer failures."""


class ConcurrencyError(PersistenceError):
    """Raised when an optimistic-version check fails (stale / concurrent write)."""


@dataclass(frozen=True, slots=True)
class Snapshot:
    """The durable current state of one aggregate (state-based, never replayed)."""

    aggregate_type: str
    aggregate_id: str
    version: int
    state: AggregateState


@runtime_checkable
class SnapshotStore(Protocol):
    """Reads/writes aggregate current-state with optimistic versioning."""

    def load(self, aggregate_type: str, aggregate_id: str) -> Snapshot | None:
        """Return the current snapshot, or None if the aggregate has none yet."""
        ...

    def save(
        self,
        aggregate_type: str,
        aggregate_id: str,
        state: AggregateState,
        expected_version: int,
    ) -> int:
        """Upsert state. ``expected_version`` 0 = first insert; otherwise the write
        only succeeds if the stored version equals it (else ConcurrencyError).
        Returns the new version (``expected_version + 1``)."""
        ...

    def all(self, aggregate_type: str) -> Sequence[Snapshot]:
        """All current snapshots of a type (used by reconciliation to find every
        in-flight OrderIntent). NOT an event log — these are current states."""
        ...


@runtime_checkable
class EventOutbox(Protocol):
    """Appends domain events for co-commit + at-least-once relay (write-only here)."""

    def add(self, event: DomainEvent) -> None:
        """Stage an event to be committed atomically with the current state change."""
        ...


@runtime_checkable
class OutboxRelay(Protocol):
    """Reads unrelayed events and marks them relayed (Monitoring's read side)."""

    def unrelayed(self, limit: int = 100) -> Sequence[DomainEvent]:
        """Events not yet relayed, in commit order."""
        ...

    def mark_relayed(self, event_ids: Sequence[str]) -> None:
        """Mark events as relayed (idempotent; safe to re-mark)."""
        ...


@runtime_checkable
class UnitOfWork(Protocol):
    """One atomic transaction boundary scoped to a single writer.

    Use as a context manager. On exit without an explicit :meth:`commit`, the
    transaction is rolled back (a forgotten commit must NOT silently persist). On
    an exception, everything is rolled back (no partial transition, RR-1/PER-5).
    """

    # Read-only (covariant) so a concrete UoW may expose a more specific store/outbox.
    @property
    def snapshots(self) -> SnapshotStore: ...
    @property
    def events(self) -> EventOutbox: ...

    def __enter__(self) -> UnitOfWork: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...


@runtime_checkable
class UnitOfWorkFactory(Protocol):
    """Begins a Unit of Work serialized per writer key (single-writer, PER-4)."""

    def begin(self, writer_key: str = "default") -> UnitOfWork:
        """Open a transaction; writes to the same ``writer_key`` are serialized."""
        ...
