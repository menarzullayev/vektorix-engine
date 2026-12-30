"""Monitoring & Control: supporting context, projection-only, no Core write-path.

Subscribes to the Domain Event stream and maintains a read model (ADR-001/E5). It
never writes back into the Core. Provides the status projection (with MT-8 halt
decomposition), the alert engine (CRITICAL never suppressed), and Core-anchored
liveness (MT-10). Telegram delivery/commands are added in P9.
"""

from __future__ import annotations

from .alerts import Alert, AlertEngine, Severity
from .health import Liveness, Readiness
from .projection import AccountStatusView, HaltStatus, StatusProjection
from .service import MonitoringService

__all__ = [
    "AccountStatusView",
    "Alert",
    "AlertEngine",
    "HaltStatus",
    "Liveness",
    "MonitoringService",
    "Readiness",
    "Severity",
    "StatusProjection",
]
