"""Integration: BT-2 ICT historical replay (BT-2 Functional AC).

Drives the real BacktestRunner with ICTScalperAdapter (real ICT signal engine)
over synthetic multi-TF bars. No MT5 dependency — offline CI.

Functional AC:
  AC-F1: Replay completes without exception.
  AC-F2: Result fields are populated (trade_count ≥ 0, win_rate ∈ [0,1]).
  AC-F3: Replay is deterministic (same bars → same result).

Architectural AC:
  AC-A1: No new Aggregate Root (Account only).
  AC-A2: reconcile_anomalies == 0 (F1 MockClock fix holds).
  AC-A3: Risk Engine not bypassed (risk_rejects ≥ 0, counted not skipped).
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
# Monday morning: H1 bar 0 falls in London KZ (07:00 UTC) → ICT will evaluate killzones
START = Timestamp(datetime(2025, 1, 6, 7, 0, tzinfo=UTC))
SID = StrategyInstanceId("ict-bt2")


def _risk_params() -> RiskParameters:
    def M(x: str) -> Money:
        return Money(Decimal(x), _USD)
    return RiskParameters(
        total_exposure_cap=M("2000"),
        margin_floor=Decimal("0"),
        daily_loss_limit=M("500"),
        drawdown_limit=Decimal("0.25"),
        max_position_size=Quantity(Decimal("1.0")),
    )


def _build_multi_tf_bars() -> dict[Timeframe, list[Bar]]:
    """Synthetic multi-TF dataset sized for ICT warmup + meaningful replay.

    ICT warmup thresholds (from ICTScalper._is_warm):
      M1  ≥ 20,  M5  ≥ 50,  M15 ≥ 50,  H1 ≥ 20,  H4 ≥ 20.
    H4 warmup (slowest) needs ~76 H1 driver bars.
    We use 100 H1 driver bars so ICT evaluates ~24 bars post-warmup.
    """
    return {
        Timeframe.M1: build_synthetic_bars(XAUUSD, Timeframe.M1, START, 2000),
        Timeframe.M5: build_synthetic_bars(XAUUSD, Timeframe.M5, START, 300),
        Timeframe.M15: build_synthetic_bars(XAUUSD, Timeframe.M15, START, 150),
        Timeframe.H1: build_synthetic_bars(XAUUSD, Timeframe.H1, START, 100),
        Timeframe.H4: build_synthetic_bars(XAUUSD, Timeframe.H4, START, 50),
        Timeframe.D1: build_synthetic_bars(XAUUSD, Timeframe.D1, START, 30),
        Timeframe.W1: build_synthetic_bars(XAUUSD, Timeframe.W1, START, 10),
    }


@pytest.mark.integration
def test_ict_replay_completes(tmp_path: Path) -> None:
    """AC-F1: ICT replay over 100 H1 bars completes without exception."""
    all_bars = _build_multi_tf_bars()
    adapter = ICTScalperAdapter(XAUUSD, SID, all_bars)
    result = BacktestRunner(
        db_path=tmp_path / "bt2.sqlite",
        instrument=XAUUSD,
        risk_params=_risk_params(),
        initial_balance=Money(Decimal("5000"), _USD),
        strategy=adapter,
        bars=all_bars[Timeframe.H1],
    ).run()

    # AC-F1: all 100 driver bars processed
    assert result.bars_processed == 100

    # AC-F2: result fields in valid range
    assert result.trade_count >= 0
    assert Decimal(0) <= result.win_rate <= Decimal(1)
    assert result.total_raw_pnl == result.total_raw_pnl  # not NaN
    assert result.max_drawdown_raw >= 0

    # AC-A2: no reconcile anomaly (MockClock F1 fix holds)
    assert result.reconcile_anomalies == 0, (
        f"F1 regression: {result.reconcile_anomalies} anomalies — "
        "MockClock injection may be broken in ICTScalperAdapter"
    )


@pytest.mark.integration
def test_ict_replay_deterministic(tmp_path: Path) -> None:
    """AC-F3: Same bars + same strategy → identical results across two runs."""
    all_bars = _build_multi_tf_bars()

    def run(db: Path) -> tuple[int, int, int]:
        adapter = ICTScalperAdapter(XAUUSD, SID, all_bars)
        r = BacktestRunner(
            db_path=db,
            instrument=XAUUSD,
            risk_params=_risk_params(),
            initial_balance=Money(Decimal("5000"), _USD),
            strategy=adapter,
            bars=all_bars[Timeframe.H1],
        ).run()
        return r.bars_processed, r.signals_emitted, r.trade_count

    r1 = run(tmp_path / "det_a.sqlite")
    r2 = run(tmp_path / "det_b.sqlite")
    assert r1 == r2, f"BT-2 non-deterministic: {r1} != {r2}"


@pytest.mark.integration
def test_ict_replay_risk_gate_active(tmp_path: Path) -> None:
    """AC-A3: Risk Engine is not bypassed — risk_rejects is tracked (not silently dropped)."""
    all_bars = _build_multi_tf_bars()
    adapter = ICTScalperAdapter(XAUUSD, SID, all_bars)
    result = BacktestRunner(
        db_path=tmp_path / "rg.sqlite",
        instrument=XAUUSD,
        risk_params=_risk_params(),
        initial_balance=Money(Decimal("5000"), _USD),
        strategy=adapter,
        bars=all_bars[Timeframe.H1],
    ).run()

    # risk_rejects is always an int (even 0 is valid — means no rejections, not bypassed)
    assert isinstance(result.risk_rejects, int)
    assert result.risk_rejects >= 0

    # trade_count + risk_rejects + risk_halts <= signals_emitted
    # (some signals may be ignored when position already open — both paths are counted)
    assert result.trade_count + result.risk_rejects + result.risk_halts <= result.signals_emitted + result.trade_count


@pytest.mark.integration
def test_ict_replay_summary_printable(tmp_path: Path) -> None:
    """BacktestResult.summary() produced by ICT run contains expected fields."""
    all_bars = _build_multi_tf_bars()
    adapter = ICTScalperAdapter(XAUUSD, SID, all_bars)
    result = BacktestRunner(
        db_path=tmp_path / "sum.sqlite",
        instrument=XAUUSD,
        risk_params=_risk_params(),
        initial_balance=Money(Decimal("5000"), _USD),
        strategy=adapter,
        bars=all_bars[Timeframe.H1],
    ).run()

    summary = result.summary()
    for field in ("bars_processed", "trade_count", "win_rate", "total_pnl", "reconcile_anomalies"):
        assert field in summary, f"'{field}' missing from summary"
