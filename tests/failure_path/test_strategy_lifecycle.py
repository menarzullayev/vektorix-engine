"""Failure-path: the Strategy lifecycle blocks every promotion/termination bypass."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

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
    InvalidLifecycleTransition,
    NakedPositionError,
    PromotionDenied,
    PromotionPolicy,
    PromotionThresholds,
    RunMetrics,
    RunMode,
    RunResult,
    StrategyInstance,
)
from vektorix.core.strategy.lifecycle import can_transition
from vektorix.core.strategy.states import StrategyState

USD = Currency("USD")
TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))
POLICY = PromotionPolicy(PromotionThresholds(Decimal("0.5"), Decimal("0.2"), 10))


def _passing(mode: RunMode) -> RunResult:
    return POLICY.seal(
        mode, RunMetrics(Decimal("0.6"), Decimal("0.1"), Money(Decimal("100"), USD), 20), TS
    )


def _new() -> StrategyInstance:
    return StrategyInstance.create(StrategyInstanceId("s1"), TenantId("t1"), AccountId("a"))


def _at_backtest_complete() -> StrategyInstance:
    s = _new()
    s.start_backtest()
    s.complete_backtest(_passing(RunMode.BACKTEST))
    return s


# ── L-3: there is NO backtest → live path (structural) ───────────────────────
def test_no_backtest_complete_to_live_transition() -> None:
    assert can_transition(StrategyState.BACKTEST_COMPLETE, StrategyState.LIVE) is False
    assert can_transition(StrategyState.IDEA, StrategyState.LIVE) is False
    assert can_transition(StrategyState.IDEA, StrategyState.PAPER_TRADING) is False


# ── Gate-1: paper requires a passing backtest ────────────────────────────────
def test_promote_to_paper_requires_passing_backtest() -> None:
    s = _new()
    s.start_backtest()  # BACKTESTING, no completed run yet
    with pytest.raises(PromotionDenied):
        s.promote_to_paper()  # Gate-1 denies: no passing BACKTEST RunResult


# ── Gate-2: live requires bound risk policy (L-6) + approval ──────────────────
def test_promote_to_live_requires_risk_policy() -> None:
    s = _at_backtest_complete()
    s.promote_to_paper()
    s.complete_paper(_passing(RunMode.PAPER))  # PAPER_COMPLETE
    # no bind_risk_policy()
    with pytest.raises(PromotionDenied):
        s.promote_to_live(Approval("founder", TS))


# ── L-5/L-10: cannot ARCHIVE / RETIRE with open positions ────────────────────
def test_cannot_retire_with_open_positions() -> None:
    s = _at_backtest_complete()
    s.promote_to_paper()
    s.begin_retire()
    with pytest.raises(NakedPositionError):
        s.mark_retired(positions_flat=False)


def test_failed_with_open_positions_cannot_archive() -> None:
    s = _new()
    s.start_backtest()
    s.complete_backtest(_passing(RunMode.BACKTEST))
    s.promote_to_paper()
    s.fail("critical error")
    assert s.state.value == "FAILED"
    with pytest.raises(NakedPositionError):
        s.archive(positions_flat=False)  # default-deny → must go RETIRING
    s.begin_retire()  # the only safe path with (possibly) open positions
    assert s.state.value == "RETIRING"


# ── L-4: resume only from HALTED ─────────────────────────────────────────────
def test_resume_requires_halted() -> None:
    s = _at_backtest_complete()
    with pytest.raises(InvalidLifecycleTransition):
        s.resume()
