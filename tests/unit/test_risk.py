"""Unit tests for the P5 Risk engine (RiskPolicy + Account risk circuits)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from vektorix.core.risk import (
    RiskDecision,
    RiskInputs,
    RiskOutcome,
    RiskParameters,
    RiskPolicy,
    trading_day_start,
)
from vektorix.core.shared_kernel import (
    AccountId,
    AccountSnapshot,
    ConnectionState,
    Currency,
    Instrument,
    Money,
    Quantity,
    Side,
    Signal,
    StrategyInstanceId,
    Timestamp,
)

USD = Currency("USD")
TS = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))
POLICY = RiskPolicy()
SIGNAL = Signal(Instrument("XAUUSD"), Side.BUY, StrategyInstanceId("s1"), TS)


def M(x: str | int) -> Money:
    return Money(Decimal(str(x)), USD)


def _params(**kw: object) -> RiskParameters:
    base: dict[str, object] = {
        "total_exposure_cap": M(1000),
        "margin_floor": Decimal(500),
        "daily_loss_limit": M(200),
        "drawdown_limit": Decimal("0.10"),
        "max_position_size": Quantity(Decimal("1.0")),
    }
    base.update(kw)
    return RiskParameters(**base)  # type: ignore[arg-type]


def _snap(**kw: object) -> AccountSnapshot:
    base: dict[str, object] = {
        "account_id": AccountId("a"),
        "balance": M(3000),
        "equity": M(3000),
        "margin": M(0),
        "total_exposure": M(300),
        "connection_state": ConnectionState.CONNECTED,
        "as_of": TS,
    }
    base.update(kw)
    return AccountSnapshot(**base)  # type: ignore[arg-type]


def _inputs(size: str = "0.5", exposure: str = "200", loss: str = "0") -> RiskInputs:
    return RiskInputs(Quantity(Decimal(size)), M(exposure), M(loss))


# ── happy path ───────────────────────────────────────────────────────────────
def test_approved_within_all_limits() -> None:
    d = POLICY.evaluate(SIGNAL, _snap(), _params(), _inputs())
    assert d.outcome is RiskOutcome.APPROVED
    assert d.sizing == Quantity(Decimal("0.5"))


def test_oversize_is_conditional_reduced() -> None:
    d = POLICY.evaluate(SIGNAL, _snap(), _params(), _inputs(size="2.0"))
    assert d.outcome is RiskOutcome.CONDITIONAL
    assert d.sizing == Quantity(Decimal("1.0"))


# ── rejections (REJECTED) ────────────────────────────────────────────────────
def test_exposure_cap_rejected() -> None:
    d = POLICY.evaluate(SIGNAL, _snap(total_exposure=M(900)), _params(), _inputs(exposure="200"))
    assert d.outcome is RiskOutcome.REJECTED
    assert d.reason is not None and "exposure" in d.reason


def test_margin_floor_rejected() -> None:
    d = POLICY.evaluate(SIGNAL, _snap(margin_level=Decimal(400)), _params(), _inputs())
    assert d.outcome is RiskOutcome.REJECTED
    assert d.reason is not None and "margin" in d.reason


# ── halts (HALTED) — capital-preservation-first ──────────────────────────────
def test_not_connected_halts() -> None:
    d = POLICY.evaluate(
        SIGNAL, _snap(connection_state=ConnectionState.DEGRADED), _params(), _inputs()
    )
    assert d.outcome is RiskOutcome.HALTED


def test_drawdown_circuit_halts() -> None:
    d = POLICY.evaluate(SIGNAL, _snap(drawdown_circuit_open=True), _params(), _inputs())
    assert d.outcome is RiskOutcome.HALTED
    assert d.reason is not None and "drawdown" in d.reason


def test_daily_loss_circuit_halts() -> None:
    d = POLICY.evaluate(SIGNAL, _snap(daily_loss_circuit_open=True), _params(), _inputs())
    assert d.outcome is RiskOutcome.HALTED


def test_manual_halt_halts() -> None:
    d = POLICY.evaluate(SIGNAL, _snap(manual_halt=True), _params(), _inputs())
    assert d.outcome is RiskOutcome.HALTED
    assert d.reason is not None and "kill-switch" in d.reason


def test_over_cap_is_reduce_only_rejected() -> None:
    d = POLICY.evaluate(SIGNAL, _snap(exposure_over_cap=True), _params(), _inputs())
    assert d.outcome is RiskOutcome.REJECTED
    assert d.reason is not None and "reduce-only" in d.reason


# ── decision invariants ──────────────────────────────────────────────────────
def test_decision_invariants() -> None:
    with pytest.raises(ValueError):
        RiskDecision(RiskOutcome.APPROVED)  # no sizing
    with pytest.raises(ValueError):
        RiskDecision(RiskOutcome.HALTED, sizing=Quantity(Decimal("1")))  # sizing on halt
    with pytest.raises(ValueError):
        RiskDecision(RiskOutcome.REJECTED)  # no reason


def test_parameters_validation() -> None:
    from vektorix.core.shared_kernel import ContractError

    with pytest.raises(ContractError):
        _params(drawdown_limit=Decimal("1.5"))  # out of (0, 1]


# ── daily-loss boundary (DST-aware) ──────────────────────────────────────────
def test_trading_day_start_is_midnight_utc() -> None:
    start = trading_day_start(TS, "UTC")
    assert start.value.hour == 0
    assert start.value <= TS.value
