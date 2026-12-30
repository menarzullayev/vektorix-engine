"""MonitoringService — drains the audit outbox into the projection + alerts.

Ties the supporting context together: it polls the transactional outbox (a PORT,
never the SQLite adapter), feeds each event into the status projection, raises a
CRITICAL alert on the events that must never be silent (circuit-opened,
reconciliation anomaly — MT-8), then marks the events relayed.

Crucially this is downstream of the DURABLE audit (MT-11): the audit lives in the
outbox regardless of whether an alert is delivered. If this service is down, the
events simply stay unrelayed and Core enforcement is unaffected (MT-10).
"""

from __future__ import annotations

from vektorix.core.shared_kernel import DomainEvent, DomainEventType, Timestamp
from vektorix.ports.persistence import OutboxRelay

from .alerts import Alert, AlertEngine, Severity
from .projection import StatusProjection

#: Events that must surface a CRITICAL, never-suppressed alert (MT-8 / anomaly).
_CRITICAL_EVENTS = frozenset(
    {
        DomainEventType.DRAWDOWN_CIRCUIT_OPENED,
        DomainEventType.DAILY_LOSS_CIRCUIT_OPENED,
        DomainEventType.RECONCILIATION_ANOMALY,
    }
)


class MonitoringService:
    def __init__(
        self, projection: StatusProjection, alerts: AlertEngine, relay: OutboxRelay
    ) -> None:
        self._projection = projection
        self._alerts = alerts
        self._relay = relay

    def poll(self) -> int:
        """Drain unrelayed events into the projection + alerts. Returns count handled."""
        events = list(self._relay.unrelayed())
        for event in events:
            self._projection.apply(event)
            self._maybe_alert(event)
        if events:
            self._relay.mark_relayed([e.event_id for e in events])
        return len(events)

    def _maybe_alert(self, event: DomainEvent) -> None:
        if event.event_type in _CRITICAL_EVENTS:
            self._alerts.emit(
                Alert(
                    key=f"{event.event_type.value}:{event.payload.get('account_id', '')}",
                    severity=Severity.CRITICAL,
                    message=f"{event.event_type.value} {dict(event.payload)}",
                    at=_event_time(event),
                )
            )


def _event_time(event: DomainEvent) -> Timestamp:
    return event.occurred_at
