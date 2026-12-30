"""Failure-path: phantom-closure prevention — the legacy #1 CRITICAL bug.

Reconciliation must NEVER close a local position from an UNREACHABLE read (None ≠
flat, I-010/I-011), and may only close on a RELIABLE snapshot WITH a broker
deal-history close confirmation (RC-1 two gates).
"""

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
from vektorix.core.execution import ReconcileOutcome, ReconciliationService
from vektorix.core.risk import RiskParameters
from vektorix.core.shared_kernel import (
    AccountId,
    BrokerPositionId,
    Currency,
    IdempotencyKey,
    IdempotencyTag,
    Instrument,
    Money,
    ProviderId,
    Quantity,
    Side,
    StrategyInstanceId,
    TenantId,
    Timestamp,
)
from vektorix.ports.broker import AccountState, OrderRequest, OrderType, SubmitResult, UnknownReason

USD = Currency("USD")
TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))
TAG = IdempotencyTag(magic=7, comment_tag="vx-1")
S1 = StrategyInstanceId("s1")
PARAMS = RiskParameters(
    Money(Decimal(1000), USD),
    Decimal(0),
    Money(Decimal(500), USD),
    Decimal("0.20"),
    Quantity(Decimal("1.0")),
)


class FakeClock:
    def now(self) -> Timestamp:
        return TS


def M(x: int) -> Money:
    return Money(Decimal(x), USD)


def _astate() -> AccountState:
    return AccountState(M(3000), M(3000), M(0), M(3000), USD, TS)


def _req(key: str) -> OrderRequest:
    return OrderRequest(
        instrument=Instrument("XAUUSD"),
        side=Side.BUY,
        order_type=OrderType.MARKET,
        volume=Quantity(Decimal("0.10")),
        client_key=IdempotencyKey(key),
        idempotency_tag=TAG,
    )


def _recon(db: Database, broker: SimBrokerAdapter, ids: count[int]) -> ReconciliationService:
    return ReconciliationService(
        db.unit_of_work_factory(), broker, FakeClock(), PARAMS, lambda: f"e{next(ids)}"
    )


def _seed_linked(
    db: Database, ids: count[int], broker: SimBrokerAdapter, key: str
) -> BrokerPositionId:
    """A CONNECTED account + a LINKED UNKNOWN intent for ``key`` + a broker position."""
    with db.unit_of_work_factory().begin("a") as uow:
        arepo = AccountRepository(uow, FakeClock(), lambda: f"e{next(ids)}")
        irepo = OrderIntentRepository(uow, FakeClock(), lambda: f"e{next(ids)}")
        a = Account.open(AccountId("a"), TenantId("t"), ProviderId("p"), USD)
        a.begin_reconnect()
        a.transport_restored()
        a.mark_reconciled()
        a.apply_broker_account(_astate())
        a.reserve_exposure(key, S1, M(200), M(1000))
        oi = OrderIntent.create(IdempotencyKey(key), AccountId("a"), S1)
        oi.mark_submit_attempted()
        oi.apply_submit_result(SubmitResult.unknown(UnknownReason.TIMEOUT))
        arepo.save(a)
        irepo.save(oi)
        uow.commit()
    return broker.execute_silently(_req(key))


def _positions(db: Database) -> int:
    with db.unit_of_work_factory().begin("a") as uow:
        a = AccountRepository(uow, FakeClock(), lambda: "z").get("a")
    assert a is not None
    return len(a.positions)


def test_unreachable_broker_does_not_close_local_positions(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "phantom.sqlite")
    ids = count(1)
    broker = SimBrokerAdapter(_astate())
    _seed_linked(db, ids, broker, "k1")
    recon = _recon(db, broker, ids)

    assert recon.reconcile("a") is ReconcileOutcome.CONSISTENT  # adopts + resolves intent
    assert _positions(db) == 1

    broker.set_unreachable(True)
    assert recon.reconcile("a") is ReconcileOutcome.UNREACHABLE
    assert _positions(db) == 1  # <-- SURVIVES (no phantom close)


def test_reachable_flat_closes_only_with_history_confirmation(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "flat.sqlite")
    ids = count(1)
    broker = SimBrokerAdapter(_astate())
    pid = _seed_linked(db, ids, broker, "k1")
    recon = _recon(db, broker, ids)
    recon.reconcile("a")
    assert _positions(db) == 1

    # Broker reachable AND a close deal recorded → Case-B close is confirmed (RC-1).
    broker.close_position(pid)
    assert recon.reconcile("a") is ReconcileOutcome.CONSISTENT
    assert _positions(db) == 0
    # exposure was released on the confirmed close (no leak)
    with db.unit_of_work_factory().begin("a") as uow:
        a = AccountRepository(uow, FakeClock(), lambda: "z").get("a")
    assert a is not None and a.exposure.total_exposure() == M(0)


def test_position_absent_without_close_deal_is_anomaly_not_closed(tmp_path: Path) -> None:
    """A position that vanishes from a reachable read but has NO close deal must be
    flagged ANOMALY and RETAINED — never silently closed (RC-1 gate 2)."""
    db = Database.open(tmp_path / "anom.sqlite")
    ids = count(1)
    broker = SimBrokerAdapter(_astate())
    pid = _seed_linked(db, ids, broker, "k1")
    recon = _recon(db, broker, ids)
    recon.reconcile("a")
    assert _positions(db) == 1

    # Remove the broker position WITHOUT a close deal (e.g. a partial/incomplete read).
    broker._positions.pop(pid, None)  # no close deal recorded
    assert recon.reconcile("a") is ReconcileOutcome.ANOMALY
    assert _positions(db) == 1  # RETAINED (not phantom-closed)


def test_unknown_intent_resolved_filled_when_broker_has_it(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "unk.sqlite")
    ids = count(1)
    broker = SimBrokerAdapter(_astate())
    _seed_linked(db, ids, broker, "k2")  # UNKNOWN intent + broker position
    recon = _recon(db, broker, ids)
    assert recon.reconcile("a") is ReconcileOutcome.CONSISTENT
    with db.unit_of_work_factory().begin("a") as uow:
        resolved = OrderIntentRepository(uow, FakeClock(), lambda: "z").get("k2")
    assert resolved is not None and resolved.state is OrderLifecycleState.FILLED
    with db.unit_of_work_factory().begin("a") as uow:
        a = AccountRepository(uow, FakeClock(), lambda: "z").get("a")
    assert a is not None and a.exposure.committed() == M(200)


def test_owned_magics_excludes_co_running_ea_position(tmp_path: Path) -> None:
    """A co-running EA's position (different magic) must NOT be adopted into our Account
    when owned_magics is set. Live: the demo had MrCasino_v7_EA sharing the account."""
    db = Database.open(tmp_path / "ea.sqlite")
    ids = count(1)
    broker = SimBrokerAdapter(_astate())
    _seed_linked(db, ids, broker, "k1")  # OUR position + intent, magic=7
    foreign = OrderRequest(  # the co-running EA's position, magic=999
        instrument=Instrument("XAUUSD"),
        side=Side.BUY,
        order_type=OrderType.MARKET,
        volume=Quantity(Decimal("0.10")),
        client_key=IdempotencyKey("ea-1"),
        idempotency_tag=IdempotencyTag(magic=999, comment_tag="ea-x"),
    )
    broker.execute_silently(foreign)
    recon = ReconciliationService(
        db.unit_of_work_factory(), broker, FakeClock(), PARAMS, lambda: f"e{next(ids)}",
        owned_magics=frozenset({7}),
    )
    assert recon.reconcile("a") is ReconcileOutcome.CONSISTENT
    assert _positions(db) == 1  # only OURS adopted; the EA's magic=999 position excluded


def test_duplicate_fill_resolved_deduped(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "dup.sqlite")
    ids = count(1)
    broker = SimBrokerAdapter(_astate())
    _seed_linked(db, ids, broker, "k3")
    broker.execute_silently(_req("k3"))  # a SECOND real fill under the same key
    recon = _recon(db, broker, ids)
    assert recon.reconcile("a") is ReconcileOutcome.ANOMALY  # duplicate is flagged
    with db.unit_of_work_factory().begin("a") as uow:
        resolved = OrderIntentRepository(uow, FakeClock(), lambda: "z").get("k3")
    assert resolved is not None
    assert resolved.state is OrderLifecycleState.FILLED_DEDUPED
    assert resolved.discovered is not None and len(resolved.discovered.tickets) == 2
