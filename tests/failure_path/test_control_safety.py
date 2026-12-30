"""Failure-path: control-surface safety (E5 TC-6 replay, HO-1/HO-7, MT-10)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from pathlib import Path

from vektorix.adapters.persistence import Database
from vektorix.adapters.telegram.notifier import TelegramNotifier
from vektorix.core.capital import Account, AccountRepository
from vektorix.core.execution import AdminGate, CommandType, ControlCommand, HumanOverrideService
from vektorix.core.execution.control import OverrideOutcome
from vektorix.core.shared_kernel import (
    AccountId,
    Currency,
    DomainEvent,
    DomainEventType,
    EventId,
    Money,
    ProviderId,
    TenantId,
    Timestamp,
)
from vektorix.ports.broker import AccountState

USD = Currency("USD")
TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))
GATE = AdminGate(frozenset({"admin-1"}))


class FakeClock:
    def now(self) -> Timestamp:
        return TS


def M(x: int) -> Money:
    return Money(Decimal(x), USD)


def _connected_db(tmp_path: Path) -> Database:
    db = Database.open(tmp_path / "safety.sqlite")
    ids = count(1)
    with db.unit_of_work_factory().begin("a") as uow:
        repo = AccountRepository(uow, FakeClock(), lambda: f"e{next(ids)}")
        a = Account.open(AccountId("a"), TenantId("t"), ProviderId("p"), USD)
        a.begin_reconnect()
        a.transport_restored()
        a.mark_reconciled()
        a.apply_broker_account(AccountState(M(3000), M(3000), M(0), M(3000), USD, TS))
        repo.save(a)
        uow.commit()
    return db


def _svc(db: Database) -> HumanOverrideService:
    return HumanOverrideService(db.unit_of_work_factory(), FakeClock(), GATE, lambda: "ev")


def test_replayed_nonce_is_rejected(tmp_path: Path) -> None:
    """TC-6: a forwarded/duplicated command (same nonce) must not execute twice."""
    db = _connected_db(tmp_path)
    svc = _svc(db)
    first = svc.execute(ControlCommand(CommandType.HALT, "admin-1", "nonce-1", "a"))
    second = svc.execute(ControlCommand(CommandType.HALT, "admin-1", "nonce-1", "a"))  # replay
    assert first is OverrideOutcome.OK
    assert second is OverrideOutcome.REPLAY_REJECTED


def test_halt_does_not_touch_broker_positions(tmp_path: Path) -> None:
    """HO-1: a kill-switch HALT blocks new entries but NEVER closes positions."""
    db = _connected_db(tmp_path)
    # give the account a local position
    with db.unit_of_work_factory().begin("a") as uow:
        from vektorix.core.capital import LocalPosition
        from vektorix.core.shared_kernel import (
            BrokerPositionId,
            Price,
            Quantity,
            Side,
            StrategyInstanceId,
        )

        arepo = AccountRepository(uow, FakeClock(), lambda: "e")
        a = arepo.get("a")
        assert a is not None
        a.reconcile_positions(
            [
                LocalPosition(
                    BrokerPositionId("p1"),
                    "XAUUSD",
                    Side.BUY,
                    Quantity(Decimal("0.1")),
                    Price(Decimal("1900")),
                    strategy_instance_id=StrategyInstanceId("s1"),  # linked → no anomaly event
                )
            ]
        )
        arepo.save(a)
        uow.commit()
    _svc(db).execute(ControlCommand(CommandType.HALT, "admin-1", "n1", "a"))
    with db.unit_of_work_factory().begin("a") as uow:
        a = AccountRepository(uow, FakeClock(), lambda: "z").get("a")
    assert a is not None
    assert a.is_manually_halted is True
    assert len(a.positions) == 1  # HALT did NOT close the position (HO-1)


def test_resume_does_not_clear_a_tripped_circuit() -> None:
    """HO-7: RESUME clears only the manual halt, NOT a drawdown circuit."""
    a = Account.open(AccountId("a"), TenantId("t"), ProviderId("p"), USD)
    a.begin_reconnect()
    a.transport_restored()
    a.mark_reconciled()
    a.apply_broker_account(AccountState(M(3000), M(3000), M(0), M(3000), USD, TS))
    a.apply_broker_account(AccountState(M(2700), M(2700), M(0), M(2700), USD, TS))
    a.refresh_drawdown_circuit(Decimal("0.10"))  # circuit OPEN
    a.halt_by_human("manual")
    a.resume_by_human()
    assert a.is_manually_halted is False
    assert a.drawdown_circuit_open is True  # circuit NOT cleared by resume (HO-7)


def test_notifier_swallows_transport_failure() -> None:
    """MT-10/BD-4: a dead alert channel must not propagate into the Core."""

    def _boom(_: str) -> None:
        raise RuntimeError("telegram down")

    notifier = TelegramNotifier(_boom)
    # must NOT raise — enforcement continues regardless of alert delivery
    notifier.notify(
        DomainEvent(EventId("e"), DomainEventType.CONNECTION_LOST, TS, {"account_id": "a"})
    )
