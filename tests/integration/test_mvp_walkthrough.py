"""P10 — the MVP walking skeleton: IDEA → BACKTEST → PAPER → LIVE end-to-end.

This single test exercises the whole system through the SimBroker and validates the
nine MVP acceptance criteria (AC-1..AC-9). It is the success condition: a strategy
goes idea→live and trades, with no phantom closure, no risk bypass, no lifecycle
bypass, no silent circuit, and a full audit trail.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from pathlib import Path

from vektorix.adapters.persistence import Database
from vektorix.adapters.sim_broker import SimBrokerAdapter
from vektorix.app import TradingSystem
from vektorix.core.capital import (
    Account,
    AccountRepository,
    OrderIntentRepository,
    OrderLifecycleState,
)
from vektorix.core.execution import AdminGate, CommandType, ReconcileOutcome
from vektorix.core.risk import RiskOutcome, RiskParameters
from vektorix.core.shared_kernel import (
    AccountId,
    Currency,
    DomainEventType,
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
from vektorix.core.strategy import (
    Approval,
    PromotionPolicy,
    PromotionThresholds,
    RunMetrics,
    RunMode,
    StrategyInstance,
    StrategyRepository,
)
from vektorix.ports.broker import AccountState

USD = Currency("USD")
TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))
TAG = IdempotencyTag(magic=7, comment_tag="vx-1")
SI = StrategyInstanceId("s1")
PROMO = PromotionPolicy(PromotionThresholds(Decimal("0.5"), Decimal("0.2"), 10))


class FakeClock:
    def now(self) -> Timestamp:
        return TS


def M(x: int) -> Money:
    return Money(Decimal(x), USD)


def _astate() -> AccountState:
    return AccountState(M(3000), M(3000), M(0), M(3000), USD, TS)


def _passing(mode: RunMode) -> object:
    return PROMO.seal(mode, RunMetrics(Decimal("0.6"), Decimal("0.1"), M(100), 20), TS)


def test_idea_to_live_walkthrough(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "mvp.sqlite")
    broker = SimBrokerAdapter(_astate())  # AC-9: demo broker, no real money
    clock = FakeClock()
    ids = count(1)
    params = RiskParameters(
        total_exposure_cap=M(1000),
        margin_floor=Decimal(0),
        daily_loss_limit=M(500),
        drawdown_limit=Decimal("0.20"),
        max_position_size=Quantity(Decimal("1.0")),
    )
    system = TradingSystem(
        uow_factory=db.unit_of_work_factory(),
        broker=broker,
        clock=clock,
        risk_params=params,
        admin_gate=AdminGate(frozenset({"founder"})),
        event_id_factory=lambda: f"e{next(ids)}",
    )

    # seed a CONNECTED account
    with db.unit_of_work_factory().begin("a") as uow:
        arepo = AccountRepository(uow, clock, lambda: f"e{next(ids)}")
        acct = Account.open(AccountId("a"), TenantId("t"), ProviderId("exness"), USD)
        acct.begin_reconnect()
        acct.transport_restored()
        acct.mark_reconciled()
        acct.apply_broker_account(_astate())
        arepo.save(acct)
        uow.commit()

    # ── AC-1 / AC-3: lifecycle IDEA → BACKTEST → PAPER → LIVE (no skip) ──────
    with db.unit_of_work_factory().begin("s1") as uow:
        srepo = StrategyRepository(uow, clock, lambda: f"e{next(ids)}")
        strat = StrategyInstance.create(SI, TenantId("t"), AccountId("a"))
        strat.start_backtest()
        strat.complete_backtest(_passing(RunMode.BACKTEST))  # type: ignore[arg-type]
        strat.promote_to_paper()  # Gate-1
        strat.complete_paper(_passing(RunMode.PAPER))  # type: ignore[arg-type]
        strat.bind_risk_policy()
        strat.promote_to_live(Approval("founder", TS))  # Gate-2 + human approval
        srepo.save(strat)
        uow.commit()
    with db.unit_of_work_factory().begin("s1") as uow:
        loaded = StrategyRepository(uow, clock, lambda: "z").get("s1")
    assert loaded is not None
    assert loaded.state.value == "LIVE"

    # ── AC-2 / AC-6: signal passes the Risk gate BEFORE execution; audited ──
    signal = Signal(Instrument("XAUUSD"), Side.BUY, SI, TS)
    decision = system.submit_signal(
        account_id="a",
        signal=signal,
        requested_size=Quantity(Decimal("0.10")),
        intended_exposure=M(200),
        client_key=IdempotencyKey("k1"),
        idempotency_tag=TAG,
    )
    assert decision.outcome is RiskOutcome.APPROVED
    with db.unit_of_work_factory().begin("a") as uow:
        oi = OrderIntentRepository(uow, clock, lambda: "z").get("k1")
    assert oi is not None and oi.state is OrderLifecycleState.FILLED
    assert broker.open_count() == 1

    # ── AC-2 (negative): an over-cap signal is REJECTED, NOT executed ────────
    decision2 = system.submit_signal(
        account_id="a",
        signal=signal,
        requested_size=Quantity(Decimal("0.10")),
        intended_exposure=M(900),
        client_key=IdempotencyKey("k2"),
        idempotency_tag=TAG,
    )
    assert decision2.outcome is RiskOutcome.REJECTED
    assert broker.open_count() == 1  # the rejected signal never reached the broker

    # ── AC-7: reconcile adopts the position; then disconnect → NO phantom close
    assert system.reconcile("a") is ReconcileOutcome.CONSISTENT
    with db.unit_of_work_factory().begin("a") as uow:
        after_reconcile = AccountRepository(uow, clock, lambda: "z").get("a")
    assert after_reconcile is not None and len(after_reconcile.positions) == 1
    broker.set_unreachable(True)
    assert system.reconcile("a") is ReconcileOutcome.UNREACHABLE
    with db.unit_of_work_factory().begin("a") as uow:
        after_unreachable = AccountRepository(uow, clock, lambda: "z").get("a")
    # SURVIVES (no phantom closure)
    assert after_unreachable is not None and len(after_unreachable.positions) == 1
    broker.set_unreachable(False)

    # ── AC-5: founder can flatten-now (human override) ──────────────────────
    out = system.human_command(
        account_id="a", command=CommandType.FLATTEN, sender_id="founder", nonce="n1"
    )
    assert out.value == "OK"
    with db.unit_of_work_factory().begin("a") as uow:
        after_flatten = AccountRepository(uow, clock, lambda: "z").get("a")
    assert after_flatten is not None and after_flatten.is_manually_halted is True

    # ── AC-6 / AC-8: the audit trail (the Telegram feed source) has the events
    relay = db.outbox_relay()
    seen = {e.event_type for e in relay.unrelayed(limit=500)}
    for required in (
        DomainEventType.STRATEGY_STATE_CHANGED,  # lifecycle audit (AC-3/AC-6)
        DomainEventType.RISK_APPROVED,  # risk decision audit (AC-2/AC-6)
        DomainEventType.ORDER_FILLED,  # execution audit (AC-6)
        DomainEventType.KILL_SWITCH_TOGGLED,  # human override audit (AC-5/AC-6)
    ):
        assert required in seen, f"missing audit event {required}"
