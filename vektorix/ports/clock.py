"""ClockPort — the Core's only source of 'now'.

Domain code must obtain time through this port, never via ``datetime.now()``
(I-007, ADR-003): it keeps the Core decoupled from wall-clock and lets a backtest
supply simulated/historical time through the SAME interface (A-006). Broker
server-time ↔ UTC conversion (the windowed reconciliation lookup, VEK-1 F-C) is
introduced with reconciliation in P8; at P1 the contract is just canonical-UTC
``now()``.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from vektorix.core.shared_kernel import Timestamp


@runtime_checkable
class ClockPort(Protocol):
    """Abstracts the current instant (timezone-aware UTC)."""

    def now(self) -> Timestamp:
        """Return the current instant as a canonical-UTC Timestamp."""
        ...
