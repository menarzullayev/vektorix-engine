#!/usr/bin/env python3
"""BT-6 Phase D: Position-sizing sweep + parameter tuning on top-3 strategies.

Goal: find the fastest path from $5,000 → $6,000 (+20% return).

Tests:
  1. ATR/EMA Baseline — lot-size sweep 0.01 → 0.04 (keep DD < 10%)
  2. Keltner Breakout — mult 1.5 / 2.0 / 2.5 (find edge-vs-noise sweet spot)
  3. Dual ROC 10/50   — threshold tightening 0.3/0.1 → 0.5/0.2 (higher quality signals)

Success: any configuration that reaches $6,000 in < 3 years (annualised return > 6.7%).
"""

from __future__ import annotations

import contextlib
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    _REPO: Path | None = Path(__file__).resolve().parents[1]
except IndexError:
    _REPO = None

if _REPO is not None:
    if str(_REPO) not in sys.path:
        sys.path.insert(0, str(_REPO))
    _LEGACY = str(_REPO / "legacy-trade" / "src")
    if _LEGACY not in sys.path:
        sys.path.insert(0, _LEGACY)


def _run_bt(BacktestRunner, strategy, bars, xauusd, risk_params, initial_balance, contract_size):
    from vektorix.backtest.runner import LEGACY_BT1_FILLS

    tmp = Path(tempfile.gettempdir()) / f"btd_{uuid.uuid4().hex[:8]}.sqlite"
    try:
        r = BacktestRunner(
            fills=LEGACY_BT1_FILLS,
            db_path=tmp,
            instrument=xauusd,
            risk_params=risk_params,
            initial_balance=initial_balance,
            strategy=strategy,
            bars=bars,
            contract_size=contract_size,
            cost_per_trade=Decimal("0"),
        )
        return r.run()
    finally:
        with contextlib.suppress(Exception):
            tmp.unlink(missing_ok=True)


def _years_to_goal(initial: Decimal, goal: Decimal, annual_pnl: Decimal) -> str:
    if annual_pnl <= 0:
        return "never"
    needed = goal - initial
    yrs = float(needed / annual_pnl)
    return f"{yrs:.1f}yr"


def main() -> None:
    try:
        import MetaTrader5 as mt5  # type: ignore[import-not-found]
    except ImportError:
        print("ERROR: MetaTrader5 not installed.")
        sys.exit(1)

    if not mt5.initialize():
        print(f"ERROR: MT5 initialize() failed: {mt5.last_error()}")
        sys.exit(1)

    import time
    time.sleep(1)
    mt5.copy_rates_from_pos("XAUUSD", 16385, 0, 200)
    time.sleep(1)

    from vektorix.backtest.atr_ema_adapter import ATREMAAdapter
    from vektorix.backtest.data import Mt5HistoricalFetcher
    from vektorix.backtest.runner import _USD, BacktestRunner
    from vektorix.backtest.strategies import KeltnerBreakoutAdapter, MomentumROCAdapter
    from vektorix.core.risk import RiskParameters
    from vektorix.core.shared_kernel import (
        Instrument,
        Money,
        Quantity,
        StrategyInstanceId,
        Timestamp,
    )
    from vektorix.ports.market_data import Timeframe

    xauusd = Instrument("XAUUSD")
    initial_balance = Money(Decimal("5000"), _USD)
    contract_size = Decimal("100")
    GOAL = Decimal("6000")
    YEARS = Decimal("6")

    risk_params = RiskParameters(
        total_exposure_cap=Money(Decimal("10000"), _USD),
        margin_floor=Decimal("0"),
        daily_loss_limit=Money(Decimal("500"), _USD),
        drawdown_limit=Decimal("0.20"),
        max_position_size=Quantity(Decimal("1.0")),
    )

    start_dt = datetime(2020, 1, 1, tzinfo=UTC)
    end_dt   = datetime(2025, 12, 31, tzinfo=UTC)
    oos_dt   = datetime(2024, 1, 1, tzinfo=UTC)

    print(f"\n{'='*68}")
    print("  BT-6 PHASE D — Position Sizing + Parameter Tuning")
    print(f"  Goal: $5,000 → $6,000 in the shortest time (DD < 10%)")
    print(f"{'='*68}\n")

    fetcher = Mt5HistoricalFetcher(mt5)
    print("Fetching XAUUSD H1 bars...")
    h1_bars = fetcher.fetch(xauusd, Timeframe.H1, Timestamp(start_dt), Timestamp(end_dt))
    mt5.shutdown()

    if not h1_bars:
        print("ERROR: No bars.")
        sys.exit(1)

    n = len(h1_bars)
    print(f"  {n:,} bars [{h1_bars[0].timestamp.value.date()} → {h1_bars[-1].timestamp.value.date()}]\n")

    OOS_PREFIX = 200
    oos_idx = next((i for i, b in enumerate(h1_bars) if b.timestamp.value >= oos_dt), n)
    oos_bars = h1_bars[max(0, oos_idx - OOS_PREFIX):]

    sid = StrategyInstanceId
    results = []

    def run_pair(name: str, strat_is, strat_oos, lot_size: Decimal) -> dict:
        r_is = _run_bt(BacktestRunner, strat_is, h1_bars, xauusd, risk_params,
                       initial_balance, contract_size)
        r_oos = _run_bt(BacktestRunner, strat_oos, oos_bars, xauusd, risk_params,
                        initial_balance, contract_size)
        pf   = float(r_is.profit_factor) if r_is.profit_factor != Decimal("Inf") else float("inf")
        oos  = float(r_oos.profit_factor) if r_oos.profit_factor != Decimal("Inf") else float("inf")
        dd   = float(r_is.max_drawdown_pct)
        pnl  = float(r_is.total_raw_pnl)
        ann  = Decimal(str(pnl)) / YEARS
        eta  = _years_to_goal(initial_balance.amount, GOAL, ann)
        return dict(name=name, lot=lot_size, tc=r_is.trade_count,
                    pf=pf, dd=dd, wr=float(r_is.win_rate)*100,
                    pnl=pnl, ann=float(ann), oos_pf=oos, eta=eta)

    # ── 1. ATR/EMA Baseline — lot sweep ───────────────────────────────────────
    print("  [ ATR/EMA Baseline — lot-size sweep ]")
    print(f"  {'Config':<28} {'TC':>4} {'PF':>6} {'DD%':>5} {'Ann$':>7} {'OOS PF':>7} {'→$6k'}")
    print(f"  {'-'*64}")

    for lot_val in ["0.01", "0.02", "0.03", "0.04"]:
        lot = Quantity(Decimal(lot_val))
        sys.stdout.write(f"  ATR/EMA lot={lot_val:<6}             running...\r")
        sys.stdout.flush()
        r = run_pair(
            f"ATR/EMA lot={lot_val}",
            ATREMAAdapter(xauusd, sid("d00"), lot_size=lot, expansion_ratio=1.1,
                          stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60),
            ATREMAAdapter(xauusd, sid("d00"), lot_size=lot, expansion_ratio=1.1,
                          stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60),
            Decimal(lot_val),
        )
        results.append(r)
        oos_s = f"{r['oos_pf']:.3f}" if r['oos_pf'] != float("inf") else "  Inf"
        print(
            f"  ATR/EMA lot={lot_val:<6}            "
            f" {r['tc']:>4}  {r['pf']:.3f}  {r['dd']:>4.1f}%"
            f"  ${r['ann']:>6.0f}  {oos_s:>7}  {r['eta']}"
        )

    # ── 2. Keltner Breakout — mult sweep ─────────────────────────────────────
    print(f"\n  [ Keltner Breakout — kelt_mult sweep ]")
    print(f"  {'Config':<28} {'TC':>4} {'PF':>6} {'DD%':>5} {'Ann$':>7} {'OOS PF':>7} {'→$6k'}")
    print(f"  {'-'*64}")

    lot = Quantity(Decimal("0.01"))
    C = dict(lot_size=lot, stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60)
    for mult in [1.5, 2.0, 2.5]:
        sys.stdout.write(f"  Keltner mult={mult:.1f}              running...\r")
        sys.stdout.flush()
        r = run_pair(
            f"Keltner mult={mult:.1f}",
            KeltnerBreakoutAdapter(xauusd, sid("d01"), ema_period=20, kelt_period=10, kelt_mult=mult, **C),
            KeltnerBreakoutAdapter(xauusd, sid("d01"), ema_period=20, kelt_period=10, kelt_mult=mult, **C),
            Decimal("0.01"),
        )
        results.append(r)
        oos_s = f"{r['oos_pf']:.3f}" if r['oos_pf'] != float("inf") else "  Inf"
        print(
            f"  Keltner mult={mult:.1f}             "
            f" {r['tc']:>4}  {r['pf']:.3f}  {r['dd']:>4.1f}%"
            f"  ${r['ann']:>6.0f}  {oos_s:>7}  {r['eta']}"
        )

    # ── 3. Dual ROC — threshold sweep ─────────────────────────────────────────
    print(f"\n  [ Dual ROC 10/50 — threshold sweep ]")
    print(f"  {'Config':<28} {'TC':>4} {'PF':>6} {'DD%':>5} {'Ann$':>7} {'OOS PF':>7} {'→$6k'}")
    print(f"  {'-'*64}")

    for ft, st in [(0.3, 0.1), (0.5, 0.2), (0.1, 0.05)]:
        label = f"ROC ft={ft} st={st}"
        sys.stdout.write(f"  {label:<28} running...\r")
        sys.stdout.flush()
        r = run_pair(
            label,
            MomentumROCAdapter(xauusd, sid("d02"), fast_period=10, slow_period=50,
                               fast_thr=ft, slow_thr=st, **C),
            MomentumROCAdapter(xauusd, sid("d02"), fast_period=10, slow_period=50,
                               fast_thr=ft, slow_thr=st, **C),
            Decimal("0.01"),
        )
        results.append(r)
        oos_s = f"{r['oos_pf']:.3f}" if r['oos_pf'] != float("inf") else "  Inf"
        print(
            f"  {label:<28}"
            f" {r['tc']:>4}  {r['pf']:.3f}  {r['dd']:>4.1f}%"
            f"  ${r['ann']:>6.0f}  {oos_s:>7}  {r['eta']}"
        )

    # ── Phase D Recommendation ────────────────────────────────────────────────
    print(f"\n{'='*68}")
    print("  PHASE D RECOMMENDATION")
    print(f"{'='*68}")

    # Best: highest annual return with DD < 10% and OOS PF > 1.3
    candidates = [r for r in results if r["dd"] < 10.0 and r["oos_pf"] > 1.3 and r["tc"] >= 20]
    if candidates:
        best = max(candidates, key=lambda x: x["ann"])
        print(f"\n  BEST RISK-ADJUSTED CONFIG:")
        print(f"  {best['name']}")
        print(f"  TC={best['tc']}  PF={best['pf']:.3f}  DD={best['dd']:.1f}%"
              f"  Ann=${best['ann']:.0f}  OOS_PF={best['oos_pf']:.3f}  → $6k in {best['eta']}")
    else:
        best = max(results, key=lambda x: x["ann"]) if results else None
        if best:
            print(f"\n  Best unconstrained: {best['name']}")
            print(f"  TC={best['tc']}  PF={best['pf']:.3f}  DD={best['dd']:.1f}%"
                  f"  Ann=${best['ann']:.0f}  → $6k in {best['eta']}")

    print(f"{'='*68}\n")


if __name__ == "__main__":
    main()
