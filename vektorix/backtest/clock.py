"""MockClock — deterministic ClockPort for replay (BT-1).

Advances bar-by-bar so every component wired to it (TradingSystem, SimBroker,
ReconciliationService) sees the SAME simulated instant — no wall-clock leakage.

Why this matters: ``ServerTimeWindow`` reconciliation queries are timestamp-bounded.
If SimBroker deal timestamps (real UTC) diverge from MockClock time (historical),
``get_deals(window)`` returns empty and reconciliation flags spurious ANOMALY.
"""

from __future__ import annotations

from vektorix.core.shared_kernel import Timestamp


class MockClock:
    """ClockPort implementation that advances on command — replay's time source."""

    def __init__(self, initial: Timestamp) -> None:
        self._current = initial

    def now(self) -> Timestamp:
        return self._current

    def advance(self, ts: Timestamp) -> None:
        if ts < self._current:
            raise ValueError(
                f"MockClock.advance must not go backwards: {ts} < {self._current}"
            )
        self._current = ts
