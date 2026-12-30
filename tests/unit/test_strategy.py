"""Unit tests for the P4 StrategyInstance aggregate (lifecycle + gates)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from pathlib import Path

from vektorix.adapters.persistence import Database
from vektorix.core.shared_kernel import (
    AccountId,
    Currency,
    Money,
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
    RunResult,
    StrategyInstance,
    StrategyRepository,
)

USD = Currency("USD")
TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))
POLICY = PromotionPolicy(PromotionThresholds(Decimal("0.5"), Decimal("0.2"), 10))


class FakeClock:
    def now(self) -> Timestamp:
        return TS


def _ss(s: StrategyInstance) -> str:
    return s.state.value


def _passing(mode: RunMode) -> RunResult:
    return POLICY.seal(
        mode, RunMetrics(Decimal("0.6"), Decimal("0.1"), Money(Decimal("100"), USD), 20), TS
    )


def _failing(mode: RunMode) -> RunResult:
    return POLICY.seal(
        mode, RunMetrics(Decimal("0.3"), Decimal("0.4"), Money(Decimal("-50"), USD), 5), TS
    )


def _new() -> StrategyInstance:
    return StrategyInstance.create(StrategyInstanceId("s1"), TenantId("t1"), AccountId("acct-1"))


# ── promotion policy seals verdict ───────────────────────────────────────────
def test_promotion_policy_seals_pass_and_fail() -> None:
    assert _passing(RunMode.BACKTEST).passed is True
    assert _failing(RunMode.BACKTEST).passed is False


# ── full IDEA → LIVE path ────────────────────────────────────────────────────
def test_full_promotion_path_idea_to_live() -> None:
    s = _new()
    assert _ss(s) == "IDEA"
    s.start_backtest()
    s.complete_backtest(_passing(RunMode.BACKTEST))
    assert _ss(s) == "BACKTEST_COMPLETE"
    s.promote_to_paper()
    assert _ss(s) == "PAPER_TRADING"
    s.complete_paper(_passing(RunMode.PAPER))
    assert _ss(s) == "PAPER_COMPLETE"
    s.bind_risk_policy()
    s.promote_to_live(Approval("founder", TS))
    assert _ss(s) == "LIVE"


# ── failing run routes to FAILED ─────────────────────────────────────────────
def test_failing_backtest_goes_failed() -> None:
    s = _new()
    s.start_backtest()
    s.complete_backtest(_failing(RunMode.BACKTEST))
    assert _ss(s) == "FAILED"
    assert s.failed_from is not None and s.failed_from.value == "BACKTESTING"


# ── halt / resume returns to origin (L-4) ────────────────────────────────────
def test_halt_resume_returns_to_origin() -> None:
    s = _new()
    s.start_backtest()
    s.complete_backtest(_passing(RunMode.BACKTEST))
    s.promote_to_paper()
    s.halt("manual pause")
    assert _ss(s) == "HALTED"
    assert s.halted_origin is not None and s.halted_origin.value == "PAPER_TRADING"
    s.resume()
    assert _ss(s) == "PAPER_TRADING"


# ── retire path ──────────────────────────────────────────────────────────────
def test_retire_to_archived() -> None:
    s = _new()
    s.start_backtest()
    s.complete_backtest(_passing(RunMode.BACKTEST))
    s.promote_to_paper()
    s.begin_retire()
    assert _ss(s) == "RETIRING"
    s.mark_retired(positions_flat=True)
    assert _ss(s) == "RETIRED"
    s.archive(positions_flat=True)
    assert _ss(s) == "ARCHIVED"


# ── serialization round-trip ─────────────────────────────────────────────────
def test_strategy_state_roundtrip() -> None:
    s = _new()
    s.start_backtest()
    s.complete_backtest(_passing(RunMode.BACKTEST))
    restored = StrategyInstance.from_state(s.to_state(), s.version)
    assert restored.state.value == "BACKTEST_COMPLETE"
    # the sealed RunResult survives the round-trip
    restored.promote_to_paper()
    assert restored.state.value == "PAPER_TRADING"


# ── repository round-trip + events ───────────────────────────────────────────
def test_repository_persists_and_emits(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "strat.sqlite")
    ids = count(1)
    f = db.unit_of_work_factory()
    with f.begin("s1") as uow:
        repo = StrategyRepository(uow, FakeClock(), lambda: f"ev-{next(ids)}")
        s = _new()
        s.start_backtest()
        s.complete_backtest(_passing(RunMode.BACKTEST))
        repo.save(s)
        uow.commit()
    with f.begin("s1") as uow:
        loaded = StrategyRepository(uow, FakeClock(), lambda: "x").get("s1")
    assert loaded is not None
    assert loaded.state.value == "BACKTEST_COMPLETE"
    assert loaded.version == 1
    # start_backtest (StateChanged) + complete_backtest (RunResultSealed + StateChanged) = 3
    assert len(db.outbox_relay().unrelayed()) == 3
