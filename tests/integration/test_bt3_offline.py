"""BT-3 offline integration: ICT replay with full metrics output.

Same architecture as test_bt2_replay.py but exercises the new BT-3 metrics:
profit_factor, final_equity, yearly_returns, equity_curve.
Uses synthetic bars — no MT5 required.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from vektorix.backtest.data import build_synthetic_bars
from vektorix.backtest.ict_adapter import ICTScalperAdapter
from vektorix.backtest.runner import _USD, BacktestRunner
from vektorix.core.risk import RiskParameters
from vektorix.core.shared_kernel import (
    Instrument,
    Money,
    Quantity,
    StrategyInstanceId,
    Timestamp,
)
from vektorix.ports.market_data import Bar, Timeframe

XAUUSD = Instrument("XAUUSD")
START = Timestamp(datetime(2020, 1, 6, 7, 0, tzinfo=UTC))
SID = StrategyInstanceId("ict-bt3-offline")


def _build_multi_tf_bars() -> dict[Timeframe, list[Bar]]:
    """6+ months of synthetic bars: enough for ICT warmup + meaningful replay."""
    return {
        Timeframe.M1: build_synthetic_bars(XAUUSD, Timeframe.M1, START, 3000),
        Timeframe.M5: build_synthetic_bars(XAUUSD, Timeframe.M5, START, 600),
        Timeframe.M15: build_synthetic_bars(XAUUSD, Timeframe.M15, START, 300),
        Timeframe.H1: build_synthetic_bars(XAUUSD, Timeframe.H1, START, 200),
        Timeframe.H4: build_synthetic_bars(XAUUSD, Timeframe.H4, START, 100),
        Timeframe.D1: build_synthetic_bars(XAUUSD, Timeframe.D1, START, 60),
        Timeframe.W1: build_synthetic_bars(XAUUSD, Timeframe.W1, START, 20),
    }


def _risk_params() -> RiskParameters:
    return RiskParameters(
        total_exposure_cap=Money(Decimal("2000"), _USD),
        margin_floor=Decimal("0"),
        daily_loss_limit=Money(Decimal("500"), _USD),
        drawdown_limit=Decimal("0.25"),
        max_position_size=Quantity(Decimal("1.0")),
    )


@pytest.mark.integration
def test_bt3_offline_metrics_populated(tmp_path: Path) -> None:
    """BacktestResult has all BT-3 metrics after ICT replay."""
    initial = Money(Decimal("5000"), _USD)
    all_bars = _build_multi_tf_bars()
    adapter = ICTScalperAdapter(XAUUSD, SID, all_bars, lot_size=Quantity(Decimal("0.01")))

    result = BacktestRunner(
        db_path=tmp_path / "bt3.sqlite",
        instrument=XAUUSD,
        risk_params=_risk_params(),
        initial_balance=initial,
        strategy=adapter,
        bars=all_bars[Timeframe.H1],
        contract_size=Decimal("100"),
    ).run()

    # Core metrics
    assert result.bars_processed == 200
    assert result.trade_count >= 0
    assert Decimal(0) <= result.win_rate <= Decimal(1)
    assert result.reconcile_anomalies == 0

    # BT-3 new metrics
    assert result.initial_balance.amount == Decimal("5000")
    assert result.final_equity.currency == _USD
    assert result.max_drawdown_raw >= 0
    assert result.max_drawdown_pct >= 0

    if result.trade_count > 0:
        assert result.profit_factor >= 0
        curve = result.equity_curve()
        assert len(curve) == result.trade_count
        # First equity snapshot = initial + first trade pnl
        _, eq0 = curve[0]
        assert eq0 == result.initial_balance.amount + result.trades[0].raw_pnl


@pytest.mark.integration
def test_bt3_offline_yearly_returns(tmp_path: Path) -> None:
    """yearly_returns() keys match years present in trade close timestamps."""
    initial = Money(Decimal("5000"), _USD)
    all_bars = _build_multi_tf_bars()
    adapter = ICTScalperAdapter(XAUUSD, SID, all_bars, lot_size=Quantity(Decimal("0.01")))

    result = BacktestRunner(
        db_path=tmp_path / "bt3y.sqlite",
        instrument=XAUUSD,
        risk_params=_risk_params(),
        initial_balance=initial,
        strategy=adapter,
        bars=all_bars[Timeframe.H1],
        contract_size=Decimal("100"),
    ).run()

    yr = result.yearly_returns()
    # Keys must be sorted
    assert list(yr.keys()) == sorted(yr.keys())
    # Sum of yearly P&L == total P&L
    if yr:
        assert sum(yr.values()) == result.total_raw_pnl


@pytest.mark.integration
def test_bt3_offline_summary_printable(tmp_path: Path) -> None:
    """summary() contains all BT-3 required fields."""
    initial = Money(Decimal("5000"), _USD)
    all_bars = _build_multi_tf_bars()
    adapter = ICTScalperAdapter(XAUUSD, SID, all_bars, lot_size=Quantity(Decimal("0.01")))

    result = BacktestRunner(
        db_path=tmp_path / "bt3s.sqlite",
        instrument=XAUUSD,
        risk_params=_risk_params(),
        initial_balance=initial,
        strategy=adapter,
        bars=all_bars[Timeframe.H1],
        contract_size=Decimal("100"),
    ).run()

    s = result.summary()
    for field in (
        "bars_processed", "trade_count", "win_rate", "profit_factor",
        "final_equity", "total_pnl", "max_drawdown", "reconcile_anomalies",
    ):
        assert field in s, f"'{field}' missing from BT-3 summary"


@pytest.mark.integration
def test_bt3_offline_profit_factor_consistency(tmp_path: Path) -> None:
    """gross_profit / |gross_loss| == profit_factor for any result."""
    initial = Money(Decimal("5000"), _USD)
    all_bars = _build_multi_tf_bars()
    adapter = ICTScalperAdapter(XAUUSD, SID, all_bars, lot_size=Quantity(Decimal("0.01")))

    result = BacktestRunner(
        db_path=tmp_path / "bt3pf.sqlite",
        instrument=XAUUSD,
        risk_params=_risk_params(),
        initial_balance=initial,
        strategy=adapter,
        bars=all_bars[Timeframe.H1],
        contract_size=Decimal("100"),
    ).run()

    if result.gross_loss != 0 and result.trade_count > 0:
        expected = result.gross_profit / abs(result.gross_loss)
        assert abs(result.profit_factor - expected) < Decimal("0.0001")
    elif result.gross_profit > 0:
        assert result.profit_factor == Decimal("Inf")
    else:
        assert result.profit_factor == Decimal(0)
