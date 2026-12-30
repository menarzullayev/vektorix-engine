"""Unit/integration tests for the P7 ExecutionService (write-ahead entry flow)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from pathlib import Path

from vektorix.adapters.persistence import Database
from vektorix.adapters.sim_broker import SimBrokerAdapter
from vektorix.core.capital import Account, AccountRepository, OrderLifecycleState
from vektorix.core.execution import ExecutionService
from vektorix.core.shared_kernel import (
    AccountId,
    Currency,
    IdempotencyKey,
    IdempotencyTag,
    Instrument,
    Money,
    ProviderId,
    Quantity,
    Side,
    Signal,
    StrategyInstanceId,
    TenantId,
    Timestamp,
)
from vektorix.ports.broker import AccountState

USD = Currency("USD")
TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))
SIGNAL = Signal(Instrument("XAUUSD"), Side.BUY, StrategyInstanceId("s1"), TS)
TAG = IdempotencyTag(magic=7, comment_tag="vx-1")


class FakeClock:
    def now(self) -> Timestamp:
        return TS


def M(x: int) -> Money:
    return Money(Decimal(x), USD)


def _astate() -> AccountState:
    return AccountState(M(3000), M(3000), M(0), M(3000), USD, TS)


def _service(tmp_path: Path) -> tuple[Database, ExecutionService, SimBrokerAdapter]:
    db = Database.open(tmp_path / "exec.sqlite")
    ids = count(1)
    f = db.unit_of_work_factory()
    with f.begin("a") as uow:
        repo = AccountRepository(uow, FakeClock(), lambda: f"e{next(ids)}")
        a = Account.open(AccountId("a"), TenantId("t"), ProviderId("p"), USD)
        a.begin_reconnect()
        a.transport_restored()
        a.mark_reconciled()
        a.apply_broker_account(_astate())
        repo.save(a)
        uow.commit()
    broker = SimBrokerAdapter(_astate())
    svc = ExecutionService(f, broker, FakeClock(), lambda: f"x{next(ids)}")
    return db, svc, broker


def _account(db: Database) -> Account:
    with db.unit_of_work_factory().begin("a") as uow:
        a = AccountRepository(uow, FakeClock(), lambda: "z").get("a")
    assert a is not None
    return a


def test_execute_entry_fills_and_commits_exposure(tmp_path: Path) -> None:
    db, svc, broker = _service(tmp_path)
    state = svc.execute_entry(
        account_id="a",
        client_key=IdempotencyKey("k1"),
        signal=SIGNAL,
        sizing=Quantity(Decimal("0.10")),
        idempotency_tag=TAG,
        intended_exposure=M(200),
        exposure_cap=M(1000),
    )
    assert state is OrderLifecycleState.FILLED
    assert broker.open_count() == 1
    assert _account(db).exposure.committed() == M(200)


def test_same_key_is_idempotent_no_double_submit(tmp_path: Path) -> None:
    _db, svc, broker = _service(tmp_path)
    for _ in range(2):  # same key twice
        svc.execute_entry(
            account_id="a",
            client_key=IdempotencyKey("k1"),
            signal=SIGNAL,
            sizing=Quantity(Decimal("0.10")),
            idempotency_tag=TAG,
            intended_exposure=M(200),
            exposure_cap=M(1000),
        )
    assert broker.open_count() == 1  # NOT 2 — idempotent


def test_rejected_releases_exposure(tmp_path: Path) -> None:
    db, svc, broker = _service(tmp_path)
    from vektorix.ports.broker import RejectReason, SubmitResult

    broker.fail_next_submit(SubmitResult.rejected(RejectReason.NO_MONEY))
    state = svc.execute_entry(
        account_id="a",
        client_key=IdempotencyKey("k2"),
        signal=SIGNAL,
        sizing=Quantity(Decimal("0.10")),
        idempotency_tag=TAG,
        intended_exposure=M(200),
        exposure_cap=M(1000),
    )
    assert state is OrderLifecycleState.REJECTED
    assert _account(db).exposure.total_exposure() == M(0)  # released
