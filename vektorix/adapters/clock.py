"""System clock adapter — the production ClockPort.

Returns the real wall-clock instant as a tz-aware UTC Timestamp. Backtest/paper
engines (P10) swap in a simulated clock implementing the same port (A-006), so
the Core never reads wall-clock directly (I-007).
"""

from __future__ import annotations

from datetime import UTC, datetime

from vektorix.core.shared_kernel import Timestamp


class SystemClock:
    """ClockPort backed by the system clock (UTC)."""

    def now(self) -> Timestamp:
        return Timestamp(datetime.now(UTC))
