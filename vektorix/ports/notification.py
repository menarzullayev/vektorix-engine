"""NotificationPort — Core's outbound emission of domain events.

The Core emits :class:`DomainEvent`s through this port toward the Monitoring &
Control supporting context (Telegram alerts + audit projection, PP-007). The
direction is one-way (Open Host / Published Events): the Core publishes; delivery,
dedup, suppression and escalation are Monitoring's concern (E5). Monitoring is
projection-only and has NO write-path back into the Core.

Safety must never depend on this port: if notification delivery dies, Core
enforcement (Risk gates, ConnectionState gates, reconciliation) continues
unaffected (BD-4 / MT-10). Hence ``notify`` is fire-and-forget and returns None.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from vektorix.core.shared_kernel import DomainEvent


@runtime_checkable
class NotificationPort(Protocol):
    """Outbound, fire-and-forget emission of domain events to Monitoring."""

    def notify(self, event: DomainEvent) -> None:
        """Emit an event. Delivery is best-effort and never blocks enforcement."""
        ...
