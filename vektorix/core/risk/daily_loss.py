"""Daily-loss day boundary (E3 DL: DST-fixed, market-timezone aware).

The daily-loss limit resets at a fixed local-time boundary in the market's
timezone, computed with a DST-aware zone (so the boundary is the same wall-clock
moment across DST changes, never drifting by an hour). The realized loss SINCE
this boundary is recomputed from broker deal history (Class-1 risk state, ADR-006)
by reconciliation (P8); this module only computes the boundary instant.
"""

from __future__ import annotations

from datetime import UTC, time, timedelta
from zoneinfo import ZoneInfo

from vektorix.core.shared_kernel import Timestamp


def trading_day_start(
    now: Timestamp, tz_name: str = "UTC", boundary: time | None = None
) -> Timestamp:
    """The most recent daily-loss boundary at/just before ``now``.

    ``boundary`` is the local wall-clock time of the reset (default midnight) in
    ``tz_name``; the result is a canonical-UTC Timestamp.
    """
    zone = ZoneInfo(tz_name)
    local_now = now.value.astimezone(zone)
    reset = boundary or time(0, 0)
    candidate = local_now.replace(hour=reset.hour, minute=reset.minute, second=0, microsecond=0)
    if candidate > local_now:
        # today's boundary hasn't happened yet → use yesterday's
        candidate = candidate - timedelta(days=1)
    return Timestamp(candidate.astimezone(UTC))
