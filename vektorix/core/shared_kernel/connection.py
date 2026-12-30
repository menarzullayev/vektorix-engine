"""ConnectionState — the Account↔broker trust state (value enum).

The five states model whether broker truth is reachable AND whether the local
projection can be trusted. The cardinal rule is **Connected ≠ Reconciled**:
``RECONCILING`` is a distinct state where the transport is back but the local
projection has not yet been verified against broker truth, so trading is HALTED.
This is the type-level root of the legacy phantom-closure fix (CS-1, I-010/I-011).

This module is the value *type* only (used by ports' Reachability mapping and by
``AccountSnapshot``); the transition machine, permissions and event emission live
in the Account aggregate (``core.capital``), because the *current* state and its
transitions are Account-owned behaviour (D-5).
"""

from __future__ import annotations

import enum


class ConnectionState(enum.Enum):
    """The Account's connection lifecycle state (E1, 5-state machine)."""

    CONNECTED = "CONNECTED"
    """Transport healthy, heartbeat fresh, AND reconciled — trading allowed."""
    DEGRADED = "DEGRADED"
    """Connected but stale (heartbeat late) — reduce-only, no new entries."""
    RECONCILING = "RECONCILING"
    """Transport back, local projection NOT yet verified — HALTED (anti-phantom)."""
    RECONNECTING = "RECONNECTING"
    """Transport dropped, actively retrying — HALTED (broker-side stops protect)."""
    DISCONNECTED = "DISCONNECTED"
    """No transport (startup / retries exhausted) — HALTED."""
