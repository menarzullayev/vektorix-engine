"""Failure-path: the drawdown circuit must NOT silently re-arm on restart (legacy #7).

ADR-006: peak_equity is durable, local-authoritative, monotone. The legacy bug
recomputed peak = current equity on restart, so a tripped drawdown circuit
silently reset and capital protection vanished. These tests prove peak survives a
crash and the circuit does not auto-close.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from vektorix.adapters.persistence import Database
from vektorix.core.capital import Account, AccountRepository
from vektorix.core.shared_kernel import (
    AccountId,
    Currency,
    Money,
    ProviderId,
    TenantId,
    Timestamp,
)
from vektorix.ports.broker import AccountState

USD = Currency("USD")
TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))


class FakeClock:
    def now(self) -> Timestamp:
        return TS


def M(x: str | int) -> Money:
    return Money(Decimal(str(x)), USD)


def _astate(equity: str | int) -> AccountState:
    return AccountState(
        balance=M(equity),
        equity=M(equity),
        margin=M(0),
        free_margin=M(equity),
        currency=USD,
        server_time=TS,
    )


def _connected() -> Account:
    a = Account.open(AccountId("a"), TenantId("t"), ProviderId("p"), USD)
    a.begin_reconnect()
    a.transport_restored()
    a.mark_reconciled()
    return a


def test_peak_only_ratchets_while_connected() -> None:
    a = _connected()
    a.apply_broker_account(_astate(3000))  # CONNECTED → peak ratchets
    assert a.peak_equity == M(3000)
    a.degrade()
    a.apply_broker_account(_astate(5000))  # DEGRADED → MUST NOT ratchet (stale, ADR-006 rule 3)
    assert a.peak_equity == M(3000)


def test_drawdown_circuit_latches_until_reset() -> None:
    a = _connected()
    a.apply_broker_account(_astate(3000))
    a.apply_broker_account(_astate(2700))  # 10% drawdown
    a.refresh_drawdown_circuit(Decimal("0.10"))
    assert a.drawdown_circuit_open is True
    # equity recovers — a latching circuit must NOT auto-close
    a.apply_broker_account(_astate(2950))
    a.refresh_drawdown_circuit(Decimal("0.10"))
    assert a.drawdown_circuit_open is True
    a.reset_drawdown_circuit()  # only a human reset clears it
    assert a.drawdown_circuit_open is False


def test_daily_loss_circuit_latches_and_is_not_force_closed() -> None:
    """A daily-loss circuit, once open, must NOT silently close when a later refresh
    passes a smaller/zero loss (the reconcile fake-0 force-close bug)."""
    a = _connected()
    a.refresh_daily_loss_circuit(M(500), M(600))  # loss 600 ≥ limit 500 → OPEN
    assert a.daily_loss_circuit_open is True
    a.refresh_daily_loss_circuit(M(500), M(0))  # a later 0-loss refresh must NOT close it
    assert a.daily_loss_circuit_open is True
    a.reset_daily_loss_circuit()  # only an explicit day/human reset clears it
    assert a.daily_loss_circuit_open is False


def test_drawdown_hwm_and_circuit_survive_restart(tmp_path: Path) -> None:
    from itertools import count

    ids = count(1)
    path = tmp_path / "dd.sqlite"
    db = Database.open(path)
    f = db.unit_of_work_factory()
    with f.begin("a") as uow:
        repo = AccountRepository(uow, FakeClock(), lambda: f"e{next(ids)}")
        a = _connected()
        a.apply_broker_account(_astate(3000))  # peak = 3000
        a.apply_broker_account(_astate(2700))  # equity drops, peak stays 3000
        a.refresh_drawdown_circuit(Decimal("0.10"))  # circuit OPENS
        assert a.drawdown_circuit_open is True
        repo.save(a)
        uow.commit()
    db.close()  # crash with the circuit open

    # Reopen from disk: peak must NOT have reset to 2700, circuit must still be open.
    db2 = Database.open(path)
    with db2.unit_of_work_factory().begin("a") as uow:
        loaded = AccountRepository(uow, FakeClock(), lambda: "e").get("a")
    assert loaded is not None
    assert loaded.peak_equity == M(3000)  # durable HWM, NOT recomputed to current equity
    assert loaded.drawdown_circuit_open is True  # circuit did NOT silently re-arm
    db2.close()
