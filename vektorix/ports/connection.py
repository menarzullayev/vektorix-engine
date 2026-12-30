"""Port-level connection reachability contract.

This is the **3-state reachability classification** an adapter reports about its
transport link to the broker on a single probe/heartbeat — the contract the
project goal names: CONNECTED / DEGRADED / UNREACHABLE.

It is deliberately NOT the Account's full connection *lifecycle* state machine.
The 5-state ``ConnectionState`` (CONNECTED / DEGRADED / RECONCILING /
RECONNECTING / DISCONNECTED), with its transitions, heartbeat thresholds and
domain-event emission, lives INSIDE the Account aggregate (E1) and is built in
**P3**. P1 only ships the reachability *contract* the port emits; the Account
consumes ``ConnectionResult`` to drive its lifecycle. Critically, an
``UNREACHABLE`` reachability MUST NEVER be read as "broker flat" (the anti-phantom
law — that distinction is enforced at the read boundary by ``BrokerReadResult``).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from vektorix.core.shared_kernel import Duration, Timestamp


class Reachability(enum.Enum):
    """Transport reachability of the broker on a single probe."""

    CONNECTED = "CONNECTED"
    """Reachable and healthy."""
    DEGRADED = "DEGRADED"
    """Reachable but impaired (e.g. high latency / partial) — trading caution."""
    UNREACHABLE = "UNREACHABLE"
    """Not reachable. NOT the same as 'flat' — never interpret as zero positions."""


@dataclass(frozen=True, slots=True)
class ConnectionResult:
    """The immutable outcome of a connect()/heartbeat() probe on a broker.

    ``error`` is an adapter-side diagnostic for audit/alert only; it MUST NOT be
    interpreted as a trading fact ("broker flat"). When reachability is CONNECTED,
    ``error`` is None.
    """

    reachability: Reachability
    observed_at: Timestamp
    latency: Duration | None = None
    auth_ok: bool | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        if self.reachability is Reachability.CONNECTED and self.error is not None:
            raise ValueError("ConnectionResult: error must be None when CONNECTED")

    @property
    def is_connected(self) -> bool:
        return self.reachability is Reachability.CONNECTED

    @property
    def is_degraded(self) -> bool:
        return self.reachability is Reachability.DEGRADED

    @property
    def is_unreachable(self) -> bool:
        return self.reachability is Reachability.UNREACHABLE
