"""Integration: BT-1 full end-to-end replay (BT-1 Functional AC).

Validates the complete pipeline under historical bar replay:
  Signal → Risk → ExecutionService → SimBroker (fill at bar close) →
  ReconciliationService → BacktestResult

Functional AC:
  AC-F1: 6-month H1 replay completes (≈ 4 320 bars, represented here by a fast
          synthetic equivalent of the same bar count for offline CI speed).
  AC-F2: RunResult is produced (trade_count, win_rate, total_raw_pnl, max_drawdown_raw).
  AC-F3: Replay is deterministic (same seed → same bars_processed / trade_count).

Architectural AC:
  AC-A1: No new Aggregate Root (only Account + StrategyInstance in the test DB).
  AC-A2: No ADR violation (checked via reconcile_anomalies == 0).
  AC-A3: SimBroker timestamps use MockClock time (F1 fix verified: no ANOMALY).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from vektorix.backtest.data import build_synthetic_bars
from vektorix.backtest.runner import _USD, LEGACY_BT1_FILLS, BacktestRunner
from vektorix.backtest.strategy import SimpleMAStrategy
from vektorix.core.risk import RiskParameters
from vektorix.core.shared_kernel import (
    Instrument,
    Money,
    Quantity,
    StrategyInstanceId,
    Timestamp,
)
from vektorix.ports.market_data import Timeframe

XAUUSD = Instrument("XAUUSD")
START = Timestamp(datetime(2025, 1, 1, tzinfo=UTC))
SID = StrategyInstanceId("e2e-ma")

_6M_H1_COUNT = 4320  # ~6 months x 20 trading days x 24 H1 bars (approx)


def _default_params() -> RiskParameters:
    def M(x: str) -> Money:
        return Money(Decimal(x), _USD)

    return RiskParameters(
        total_exposure_cap=M("2000"),
        margin_floor=Decimal("0"),
        daily_loss_limit=M("500"),
        drawdown_limit=Decimal("0.25"),
        max_position_size=Quantity(Decimal("1.0")),
    )


@pytest.mark.integration
def test_6_month_h1_replay_completes(tmp_path: Path) -> None:
    """AC-F1: 4 320-bar replay runs to completion without exception."""
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, _6M_H1_COUNT)
    strat = SimpleMAStrategy(XAUUSD, SID, fast=5, slow=20)
    runner = BacktestRunner(
        db_path=tmp_path / "bt6m.sqlite",
        instrument=XAUUSD,
        risk_params=_default_params(),
        initial_balance=Money(Decimal("5000"), _USD),
        strategy=strat,
        bars=bars,
    )
    result = runner.run()

    # AC-F1
    assert result.bars_processed == _6M_H1_COUNT

    # AC-F2: RunResult is populated
    assert result.trade_count >= 0
    assert isinstance(result.win_rate, Decimal)
    assert isinstance(result.total_raw_pnl, Decimal)
    assert isinstance(result.max_drawdown_raw, Decimal)
    assert result.max_drawdown_raw >= 0

    # AC-A2: No reconcile ANOMALY (F1 fix works: MockClock timestamps match window)
    assert result.reconcile_anomalies == 0, (
        f"reconcile_anomalies={result.reconcile_anomalies} — "
        "F1 (SimBroker wall-clock gap) may not be fixed"
    )


@pytest.mark.integration
def test_result_summary_is_printable(tmp_path: Path) -> None:
    """BacktestResult.summary() produces readable output."""
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 200)
    strat = SimpleMAStrategy(XAUUSD, SID, fast=5, slow=20)
    result = BacktestRunner(
        db_path=tmp_path / "s.sqlite",
        instrument=XAUUSD,
        risk_params=_default_params(),
        initial_balance=Money(Decimal("5000"), _USD),
        strategy=strat,
        bars=bars,
    ).run()
    summary = result.summary()
    assert "bars_processed" in summary
    assert "trade_count" in summary
    assert "win_rate" in summary
    assert "total_pnl" in summary


@pytest.mark.integration
def test_replay_deterministic(tmp_path: Path) -> None:
    """AC-F3: Same bars + strategy → same results across two independent runs."""
    bars = build_synthetic_bars(XAUUSD, Timeframe.H1, START, 500)

    def run(db: Path) -> tuple[int, int, int]:
        strat = SimpleMAStrategy(XAUUSD, SID, fast=5, slow=20)
        r = BacktestRunner(
            db_path=db,
            instrument=XAUUSD,
            risk_params=_default_params(),
            initial_balance=Money(Decimal("5000"), _USD),
            strategy=strat,
            bars=bars,
        ).run()
        return r.bars_processed, r.signals_emitted, r.trade_count

    r1 = run(tmp_path / "det_a.sqlite")
    r2 = run(tmp_path / "det_b.sqlite")
    assert r1 == r2, f"Non-deterministic: {r1} != {r2}"


@pytest.mark.integration
def test_no_trades_when_no_crossover(tmp_path: Path) -> None:
    """Monotonically increasing prices → no crossover → no signals → no trades."""
    from datetime import timedelta
    from decimal import Decimal as D

    from vektorix.core.shared_kernel import Price
    from vektorix.ports.market_data import Bar

    # 25 bars that monotonically increase — fast SMA always > slow SMA after warmup,
    # so there is only ONE crossover (the first BUY) and no reversal.
    ts_start = START
    bars = []
    price = Decimal("1900")
    for i in range(25):
        ts = Timestamp(ts_start.value + timedelta(hours=i))
        bars.append(Bar(
            instrument=XAUUSD,
            timeframe=Timeframe.H1,
            timestamp=ts,
            open=Price(price),
            high=Price(price + D("1")),
            low=Price(price - D("0.5")),
            close=Price(price + D("0.5")),
            volume=Decimal("100"),
        ))
        price += Decimal("2")

    strat = SimpleMAStrategy(XAUUSD, SID, fast=5, slow=20)
    result = BacktestRunner(
        fills=LEGACY_BT1_FILLS,  # an open position is not closed at the end of the data
        db_path=tmp_path / "mono.sqlite",
        instrument=XAUUSD,
        risk_params=_default_params(),
        initial_balance=Money(Decimal("5000"), _USD),
        strategy=strat,
        bars=bars,
    ).run()

    # At most 1 signal (the first BUY crossover at bar 20) and 0 completed trades
    # (no SELL signal ever fires to close).
    assert result.trade_count == 0
    assert result.reconcile_anomalies == 0
