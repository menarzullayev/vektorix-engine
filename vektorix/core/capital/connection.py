"""ConnectionState transition rules, trading permissions, and event mapping (E1).

The allowed transitions encode T1..T9; everything else is forbidden — most
importantly RECONNECTING→CONNECTED and DISCONNECTED→CONNECTED are NOT allowed
(you must pass through RECONCILING first, CS-1). Trading permissions implement
CS-2/CS-3: new entries only in CONNECTED, reduce-only in DEGRADED, fully halted
otherwise.
"""

from __future__ import annotations

from vektorix.core.shared_kernel import ConnectionState, DomainEventType

_C = ConnectionState

#: from → allowed set of next states (T1..T9, E1 ConnectionState spec).
_ALLOWED: dict[ConnectionState, frozenset[ConnectionState]] = {
    _C.DISCONNECTED: frozenset({_C.RECONNECTING}),  # T1
    _C.RECONNECTING: frozenset({_C.RECONCILING, _C.DISCONNECTED}),  # T2, T7
    _C.RECONCILING: frozenset({_C.CONNECTED, _C.RECONNECTING}),  # T3, T8
    _C.CONNECTED: frozenset({_C.DEGRADED, _C.RECONNECTING}),  # T4, T9
    _C.DEGRADED: frozenset({_C.CONNECTED, _C.RECONNECTING}),  # T5, T6
}


def can_transition(frm: ConnectionState, to: ConnectionState) -> bool:
    """True iff ``frm → to`` is one of the allowed E1 transitions."""
    return to in _ALLOWED.get(frm, frozenset())


def is_new_entry_allowed(state: ConnectionState) -> bool:
    """CS-2: new entries only when CONNECTED (fresh + reconciled)."""
    return state is ConnectionState.CONNECTED


def is_reduce_only_allowed(state: ConnectionState) -> bool:
    """Manage/close allowed when CONNECTED or DEGRADED (DEGRADED = reduce-only)."""
    return state in (ConnectionState.CONNECTED, ConnectionState.DEGRADED)


def is_trading_halted(state: ConnectionState) -> bool:
    """CS-3: RECONCILING/RECONNECTING/DISCONNECTED block all broker orders."""
    return state in (
        ConnectionState.RECONCILING,
        ConnectionState.RECONNECTING,
        ConnectionState.DISCONNECTED,
    )


def transition_event(frm: ConnectionState, to: ConnectionState) -> DomainEventType | None:
    """The audit event a transition emits (CS-4), or None for an intermediate step."""
    if to is ConnectionState.CONNECTED:
        return DomainEventType.CONNECTION_RESTORED
    if to is ConnectionState.DEGRADED:
        return DomainEventType.CONNECTION_DEGRADED
    if to in (ConnectionState.RECONNECTING, ConnectionState.DISCONNECTED):
        return DomainEventType.CONNECTION_LOST
    return None  # → RECONCILING: transient recovery step, no catalog event
