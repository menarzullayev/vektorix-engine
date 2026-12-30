"""Failure-path: a tripped circuit must NEVER be silent (E5 MT-8) — end to end.

Account → outbox (durable audit) → MonitoringService → projection + CRITICAL alert.
The legacy #7 gap let a daily/drawdown cap trip with no event, so /status showed
"live" and the founder added capital into a halted system. Here the open-circuit
event flows through the durable outbox and surfaces both in the decomposed status
and as an un-suppressable CRITICAL alert.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import count
from pathlib import Path

from vektorix.adapters.persistence import Database
from vektorix.core.capital import Account, AccountRepository
from vektorix.core.shared_kernel import (
    AccountId,
    Currency,
    Duration,
    Money,
    ProviderId,
    TenantId,
    Timestamp,
)
from vektorix.monitoring import Alert, AlertEngine, MonitoringService, Severity, StatusProjection
from vektorix.ports.broker import AccountState

USD = Currency("USD")
T0 = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))


class FakeClock:
    def now(self) -> Timestamp:
        return T0


class RecordingAlerts(AlertEngine):
    def __init__(self) -> None:
        super().__init__(Duration.from_milliseconds(0))
        self.delivered: list[Alert] = []

    def emit(self, alert: Alert) -> bool:
        ok = super().emit(alert)
        if ok:
            self.delivered.append(alert)
        return ok


def M(x: int) -> Money:
    return Money(Decimal(x), USD)


def _astate(equity: int) -> AccountState:
    return AccountState(M(equity), M(equity), M(0), M(equity), USD, T0)


def test_open_circuit_is_visible_and_alerts(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "mon.sqlite")
    projection = StatusProjection()
    alerts = RecordingAlerts()
    service = MonitoringService(projection, alerts, db.outbox_relay())
    ids = count(1)

    # An account trips its drawdown circuit; the event lands in the durable outbox.
    f = db.unit_of_work_factory()
    with f.begin("a") as uow:
        repo = AccountRepository(uow, FakeClock(), lambda: f"e{next(ids)}")
        a = Account.open(AccountId("a"), TenantId("t"), ProviderId("p"), USD)
        a.begin_reconnect()
        a.transport_restored()
        a.mark_reconciled()
        a.apply_broker_account(_astate(3000))
        a.apply_broker_account(_astate(2700))
        a.refresh_drawdown_circuit(Decimal("0.10"))  # circuit OPENS → event emitted
        repo.save(a)
        uow.commit()

    handled = service.poll()
    assert handled >= 1

    # 1) the circuit is VISIBLE in the decomposed status (not hidden behind "halted")
    now = Timestamp(T0.value + timedelta(seconds=1))
    halt = projection.halt_decomposition("a", now, Duration.from_milliseconds(60_000))
    assert any("drawdown" in r.lower() for r in halt.reasons)
    assert halt.is_trading_blocked is True

    # 2) a CRITICAL, un-suppressable alert was delivered
    assert any(al.severity is Severity.CRITICAL for al in alerts.delivered)


def test_audit_survives_even_if_monitoring_never_polls(tmp_path: Path) -> None:
    """MT-11: the audit is durable in the outbox regardless of alert delivery."""
    db = Database.open(tmp_path / "audit.sqlite")
    ids = count(1)
    f = db.unit_of_work_factory()
    with f.begin("a") as uow:
        repo = AccountRepository(uow, FakeClock(), lambda: f"e{next(ids)}")
        a = Account.open(AccountId("a"), TenantId("t"), ProviderId("p"), USD)
        a.begin_reconnect()
        repo.save(a)
        uow.commit()
    # Monitoring never runs — the audit event is still durably present.
    assert len(db.outbox_relay().unrelayed()) >= 1
