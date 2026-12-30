"""Unit tests for the P9 Human Override + Telegram control surface (E5 TC/HO)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from pathlib import Path

from vektorix.adapters.persistence import Database
from vektorix.adapters.telegram.notifier import TelegramNotifier
from vektorix.adapters.telegram.surface import TelegramControlSurface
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
    db = Database.open(tmp_path / "ho.sqlite")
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


def _account(db: Database) -> Account:
    with db.unit_of_work_factory().begin("a") as uow:
        a = AccountRepository(uow, FakeClock(), lambda: "z").get("a")
    assert a is not None
    return a


def _svc(db: Database) -> HumanOverrideService:
    return HumanOverrideService(db.unit_of_work_factory(), FakeClock(), GATE, lambda: "ev")


# ── admin gate (TC-1: sender user-id) ────────────────────────────────────────
def test_admin_gate_authorizes_by_sender() -> None:
    assert GATE.is_authorized("admin-1") is True
    assert GATE.is_authorized("stranger") is False


def test_unauthorized_sender_rejected(tmp_path: Path) -> None:
    db = _connected_db(tmp_path)
    out = _svc(db).execute(ControlCommand(CommandType.HALT, "stranger", "n1", "a"))
    assert out is OverrideOutcome.UNAUTHORIZED
    assert _account(db).is_manually_halted is False  # nothing happened


# ── HALT / RESUME ────────────────────────────────────────────────────────────
def test_halt_blocks_new_entries_then_resume_clears() -> None:
    # (in-memory, no persistence needed for the Account semantics)
    a = Account.open(AccountId("a"), TenantId("t"), ProviderId("p"), USD)
    a.begin_reconnect()
    a.transport_restored()
    a.mark_reconciled()

    def can() -> bool:  # bool indirection so mypy does not narrow across mutations
        return a.can_open_new_entry

    assert can() is True
    a.halt_by_human("manual")
    assert can() is False  # kill-switch blocks new entries
    a.resume_by_human()
    assert can() is True


def test_halt_via_service(tmp_path: Path) -> None:
    db = _connected_db(tmp_path)
    out = _svc(db).execute(ControlCommand(CommandType.HALT, "admin-1", "n1", "a"))
    assert out is OverrideOutcome.OK
    assert _account(db).is_manually_halted is True


# ── Telegram surface (auth by sender, not chat) ──────────────────────────────
def test_surface_routes_command(tmp_path: Path) -> None:
    db = _connected_db(tmp_path)
    surface = TelegramControlSurface(_svc(db), "a")
    out = surface.handle_command(sender_id="admin-1", text="/halt now", nonce="n1")
    assert out is OverrideOutcome.OK
    assert surface.handle_command(sender_id="admin-1", text="/unknown", nonce="n2") is None


# ── notifier ─────────────────────────────────────────────────────────────────
def test_notifier_formats_and_sends() -> None:
    sent: list[str] = []
    notifier = TelegramNotifier(sent.append)
    notifier.notify(
        DomainEvent(EventId("e"), DomainEventType.DRAWDOWN_CIRCUIT_OPENED, TS, {"account_id": "a"})
    )
    assert len(sent) == 1
    assert "DrawdownCircuitOpened" in sent[0]
