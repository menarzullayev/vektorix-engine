"""Failure-path: write-ahead durability + UNKNOWN-blocks-resubmit (ADR-004)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from pathlib import Path

from vektorix.adapters.persistence import Database
from vektorix.adapters.sim_broker import SimBrokerAdapter
from vektorix.core.capital import (
    Account,
    AccountRepository,
    OrderIntent,
    OrderIntentRepository,
    OrderLifecycleState,
)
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
from vektorix.ports.broker import AccountState, SubmitResult, UnknownReason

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


def _seed_connected_account(db: Database, ids: count[int]) -> None:
    with db.unit_of_work_factory().begin("a") as uow:
        repo = AccountRepository(uow, FakeClock(), lambda: f"e{next(ids)}")
        a = Account.open(AccountId("a"), TenantId("t"), ProviderId("p"), USD)
        a.begin_reconnect()
        a.transport_restored()
        a.mark_reconciled()
        a.apply_broker_account(_astate())
        repo.save(a)
        uow.commit()


def test_write_ahead_marker_is_durable_before_submit(tmp_path: Path) -> None:
    """Phase-1 commit (reserve + SUBMIT_ATTEMPTED) survives a crash before submit."""
    path = tmp_path / "wa.sqlite"
    db = Database.open(path)
    ids = count(1)
    _seed_connected_account(db, ids)
    # Manually do ONLY phase 1 (write-ahead), then "crash".
    with db.unit_of_work_factory().begin("a") as uow:
        arepo = AccountRepository(uow, FakeClock(), lambda: f"e{next(ids)}")
        irepo = OrderIntentRepository(uow, FakeClock(), lambda: f"e{next(ids)}")
        account = arepo.get("a")
        assert account is not None
        account.reserve_exposure("k1", StrategyInstanceId("s1"), M(200), M(1000))
        intent = OrderIntent.create(IdempotencyKey("k1"), AccountId("a"), StrategyInstanceId("s1"))
        intent.mark_submit_attempted()
        arepo.save(account)
        irepo.save(intent)
        uow.commit()  # write-ahead committed
    db.close()  # crash before order_send

    db2 = Database.open(path)
    with db2.unit_of_work_factory().begin("a") as uow:
        recovered = OrderIntentRepository(uow, FakeClock(), lambda: "z").get("k1")
        recovered_account = AccountRepository(uow, FakeClock(), lambda: "z").get("a")
    assert recovered is not None
    assert recovered.state is OrderLifecycleState.SUBMIT_ATTEMPTED  # → reconcile resolves
    assert recovered_account is not None
    assert recovered_account.exposure.reserved() == M(200)  # exposure still held
    db2.close()


def test_unknown_holds_exposure_and_blocks_resubmit(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "unk.sqlite")
    ids = count(1)
    _seed_connected_account(db, ids)
    broker = SimBrokerAdapter(_astate())
    broker.fail_next_submit(SubmitResult.unknown(UnknownReason.TIMEOUT))
    svc = ExecutionService(db.unit_of_work_factory(), broker, FakeClock(), lambda: f"x{next(ids)}")

    def _entry() -> OrderLifecycleState:
        return svc.execute_entry(
            account_id="a",
            client_key=IdempotencyKey("k1"),
            signal=SIGNAL,
            sizing=Quantity(Decimal("0.10")),
            idempotency_tag=TAG,
            intended_exposure=M(200),
            exposure_cap=M(1000),
        )

    assert _entry() is OrderLifecycleState.UNKNOWN

    # exposure is HELD (not released — we don't know if it executed)
    with db.unit_of_work_factory().begin("a") as uow:
        account = AccountRepository(uow, FakeClock(), lambda: "z").get("a")
    assert account is not None
    assert account.exposure.reserved() == M(200)

    # a second attempt with the SAME key must NOT resubmit (would risk a duplicate)
    assert _entry() is OrderLifecycleState.UNKNOWN
    assert broker.open_count() == 0  # nothing executed; no resend
