"""Alert engine (E5 AL-1..7).

Generates and de-duplicates alerts. The load-bearing rule is **AL-7/AL-2: a
CRITICAL alert is NEVER suppressed** — only non-critical alerts are deduped within
a window. Alerts are droppable (delivery is best-effort); the durable record is the
audit outbox, NOT this engine (MT-11, audit ≠ alert).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from vektorix.core.shared_kernel import Duration, Timestamp


class Severity(enum.Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True, slots=True)
class Alert:
    key: str
    severity: Severity
    message: str
    at: Timestamp


class AlertEngine:
    """De-dupes non-critical alerts within a window; CRITICAL always passes."""

    def __init__(self, dedup_window: Duration) -> None:
        self._window = dedup_window
        self._last_emitted: dict[str, Timestamp] = {}

    def emit(self, alert: Alert) -> bool:
        """Return True if the alert is delivered, False if suppressed as a duplicate."""
        if alert.severity is Severity.CRITICAL:
            # AL-7: critical alerts are never suppressed, period.
            self._last_emitted[alert.key] = alert.at
            return True
        last = self._last_emitted.get(alert.key)
        if last is not None and (alert.at.value - last.value) <= self._window.value:
            return False  # duplicate non-critical within the window → suppressed
        self._last_emitted[alert.key] = alert.at
        return True
