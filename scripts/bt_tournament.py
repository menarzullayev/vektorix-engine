#!/usr/bin/env python3
"""BT-6 Tournament: 12 XAUUSD H1 strategies, 2020-2025.

Runs ATR/EMA baseline + 11 new strategies in a single MT5 session.
Produces a ranked leaderboard with full-period (IS) metrics and OOS validation.

No transaction costs during tournament — fair raw-edge comparison.
Tier thresholds (post-OOS confirmation):
  PLATINUM : PF > 2.5, DD < 8%,  TC > 150
  GOLD     : PF > 1.8, DD < 10%, TC > 100
  SILVER   : PF > 1.3, DD < 15%, TC >= 20
  WEAK     : PF >= 1.0 but below Silver
  REJECT   : PF < 1.0
"""

from __future__ import annotations

import contextlib
import os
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
    _LEGACY_SRC = str(_REPO / "legacy-trade" / "src")
    if _LEGACY_SRC not in sys.path:
        sys.path.insert(0, _LEGACY_SRC)


def _run(runner_cls, strategy_obj, bars, risk_params, initial_balance, contract_size, xauusd):
    from vektorix.backtest.runner import LEGACY_BT1_FILLS

    tmp = Path(tempfile.gettempdir()) / f"bt6_{uuid.uuid4().hex[:8]}.sqlite"
    try:
        r = runner_cls(
            fills=LEGACY_BT1_FILLS,
            db_path=tmp,
            instrument=xauusd,
            risk_params=risk_params,
            initial_balance=initial_balance,
            strategy=strategy_obj,
            bars=bars,
            contract_size=contract_size,
            cost_per_trade=Decimal("0"),
        )
        return r.run()
    finally:
        with contextlib.suppress(Exception):
            tmp.unlink(missing_ok=True)


def _verdict(tc: int, pf: float, dd: float, oos_pf: float) -> str:
    if tc < 5:
        return "INSUFF"
    if pf < 1.0:
        return "REJECT"
    if oos_pf < 1.0:
        return "OVERFIT"
    if pf >= 2.5 and dd <= 8.0 and tc >= 150:
        return "PLATINUM"
    if pf >= 1.8 and dd <= 10.0 and tc >= 100:
        return "GOLD"
    if pf >= 1.3 and dd <= 15.0 and tc >= 20:
        return "SILVER"
    if pf >= 1.0:
        return "WEAK"
    return "REJECT"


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
    _warm = mt5.copy_rates_from_pos("XAUUSD", 16385, 0, 200)
    if _warm is not None and len(_warm) > 0:
        time.sleep(1)

    from vektorix.backtest.atr_ema_adapter import ATREMAAdapter
    from vektorix.backtest.data import Mt5HistoricalFetcher
    from vektorix.backtest.runner import _USD, BacktestResult, BacktestRunner
    from vektorix.backtest.strategies import (
        BollingerBreakoutAdapter,
        ChandelierExitAdapter,
        DonchianBreakoutAdapter,
        KeltnerBreakoutAdapter,
        LondonBreakoutAdapter,
        MACDCrossoverAdapter,
        MomentumROCAdapter,
        RSIMomentumAdapter,
        SuperTrendAdapter,
        SwingMomentumAdapter,
        TripleEMAAdapter,
    )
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
    lot = Quantity(Decimal("0.01"))
    initial_balance = Money(Decimal("5000"), _USD)
    contract_size = Decimal("100")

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

    print(f"\n{'='*72}")
    print("  BT-6 TOURNAMENT  —  XAUUSD H1  —  12 Strategies")
    print(f"  IS: 2020-01-01 → 2025-12-31  |  OOS: 2024-01-01+")
    print(f"  Balance: $5,000  |  Lot: 0.01  |  SL=2×ATR  TP=4×ATR  |  No costs")
    print(f"{'='*72}\n")

    fetcher = Mt5HistoricalFetcher(mt5)
    print("Fetching XAUUSD H1 bars (2020-2025) ...")
    h1_bars = fetcher.fetch(xauusd, Timeframe.H1, Timestamp(start_dt), Timestamp(end_dt))
    mt5.shutdown()

    if not h1_bars:
        print("ERROR: No H1 bars returned.")
        sys.exit(1)

    n_bars = len(h1_bars)
    print(f"  {n_bars:,} bars  [{h1_bars[0].timestamp.value.date()} → {h1_bars[-1].timestamp.value.date()}]")

    OOS_PREFIX = 200
    oos_idx = next((i for i, b in enumerate(h1_bars) if b.timestamp.value >= oos_dt), n_bars)
    oos_bars = h1_bars[max(0, oos_idx - OOS_PREFIX):]
    print(f"  OOS slice: {len(oos_bars):,} bars (incl. {OOS_PREFIX}-bar warmup prefix from 2023)\n")

    sid = StrategyInstanceId
    C = dict(lot_size=lot, stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60)

    strategies: list[tuple[str, object, object]] = [
        ("ATR/EMA Baseline",
         ATREMAAdapter(xauusd, sid("s00"), lot_size=lot, expansion_ratio=1.1,
                       stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60),
         ATREMAAdapter(xauusd, sid("s00"), lot_size=lot, expansion_ratio=1.1,
                       stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60)),
        ("Donchian Breakout",
         DonchianBreakoutAdapter(xauusd, sid("s01"), period=20, **C),
         DonchianBreakoutAdapter(xauusd, sid("s01"), period=20, **C)),
        ("Bollinger Breakout",
         BollingerBreakoutAdapter(xauusd, sid("s02"), period=20, num_std=2.0, **C),
         BollingerBreakoutAdapter(xauusd, sid("s02"), period=20, num_std=2.0, **C)),
        ("SuperTrend 10/3",
         SuperTrendAdapter(xauusd, sid("s03"), st_period=10, st_mult=3.0, **C),
         SuperTrendAdapter(xauusd, sid("s03"), st_period=10, st_mult=3.0, **C)),
        ("RSI Momentum",
         RSIMomentumAdapter(xauusd, sid("s04"), rsi_period=14, rsi_threshold=50.0, **C),
         RSIMomentumAdapter(xauusd, sid("s04"), rsi_period=14, rsi_threshold=50.0, **C)),
        ("MACD Crossover",
         MACDCrossoverAdapter(xauusd, sid("s05"), fast=12, slow=26, signal_period=9, **C),
         MACDCrossoverAdapter(xauusd, sid("s05"), fast=12, slow=26, signal_period=9, **C)),
        ("Keltner Breakout",
         KeltnerBreakoutAdapter(xauusd, sid("s06"), ema_period=20, kelt_period=10, kelt_mult=2.0, **C),
         KeltnerBreakoutAdapter(xauusd, sid("s06"), ema_period=20, kelt_period=10, kelt_mult=2.0, **C)),
        ("Chandelier Exit",
         ChandelierExitAdapter(xauusd, sid("s07"), period=22, mult=3.0, **C),
         ChandelierExitAdapter(xauusd, sid("s07"), period=22, mult=3.0, **C)),
        ("Triple EMA 5/13/21",
         TripleEMAAdapter(xauusd, sid("s08"), fast=5, mid=13, slow=21, **C),
         TripleEMAAdapter(xauusd, sid("s08"), fast=5, mid=13, slow=21, **C)),
        ("Dual ROC 10/50",
         MomentumROCAdapter(xauusd, sid("s09"), fast_period=10, slow_period=50,
                            fast_thr=0.3, slow_thr=0.1, **C),
         MomentumROCAdapter(xauusd, sid("s09"), fast_period=10, slow_period=50,
                            fast_thr=0.3, slow_thr=0.1, **C)),
        ("Swing Momentum",
         SwingMomentumAdapter(xauusd, sid("s10"), swing_period=10, ema_period=50, **C),
         SwingMomentumAdapter(xauusd, sid("s10"), swing_period=10, ema_period=50, **C)),
        ("London Breakout",
         LondonBreakoutAdapter(xauusd, sid("s11"), lot_size=lot,
                               stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60),
         LondonBreakoutAdapter(xauusd, sid("s11"), lot_size=lot,
                               stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60)),
    ]

    print(f"  {'Strategy':<22}  {'TC':>4}  {'IS PF':>6}  {'DD%':>5}  {'WR%':>4}  {'PnL':>8}  {'OOS PF':>7}")
    print(f"  {'-'*68}")

    results: list[dict] = []
    total = len(strategies)

    for idx, (name, strat_full, strat_oos) in enumerate(strategies):
        sys.stdout.write(f"  [{idx+1:2d}/{total}] {name:<22}  running IS...")
        sys.stdout.flush()

        r_full: BacktestResult = _run(
            BacktestRunner, strat_full, h1_bars, risk_params,
            initial_balance, contract_size, xauusd,
        )

        sys.stdout.write(f"\r  [{idx+1:2d}/{total}] {name:<22}  running OOS...")
        sys.stdout.flush()

        r_oos: BacktestResult = _run(
            BacktestRunner, strat_oos, oos_bars, risk_params,
            initial_balance, contract_size, xauusd,
        )

        pf  = float(r_full.profit_factor) if r_full.profit_factor != Decimal("Inf") else float("inf")
        oos = float(r_oos.profit_factor)  if r_oos.profit_factor  != Decimal("Inf") else float("inf")
        dd  = float(r_full.max_drawdown_pct)
        wr  = float(r_full.win_rate) * 100
        pnl = float(r_full.total_raw_pnl)
        tc  = r_full.trade_count

        results.append(dict(name=name, tc=tc, pf=pf, dd=dd, wr=wr, pnl=pnl,
                            oos_pf=oos, oos_tc=r_oos.trade_count, result=r_full))

        pf_s  = f"{pf:.3f}"  if pf  != float("inf") else "   Inf"
        oos_s = f"{oos:.3f}" if oos != float("inf") else "   Inf"
        sys.stdout.write(
            f"\r  [{idx+1:2d}/{total}] {name:<22}  {tc:>4}  {pf_s:>6}  {dd:>4.1f}%"
            f"  {wr:>3.0f}%  ${pnl:>+7.0f}  {oos_s:>7}\n"
        )
        sys.stdout.flush()

    # ── Leaderboard ───────────────────────────────────────────────────────────
    results.sort(key=lambda x: x["pf"] if x["pf"] != float("inf") else 9999.0, reverse=True)

    print(f"\n{'='*72}")
    print("  BT-6 TOURNAMENT LEADERBOARD  (ranked by IS Profit Factor)")
    print(f"{'='*72}")
    print(f"  {'#':<2}  {'Strategy':<22}  {'TC':>4}  {'IS PF':>6}  {'DD%':>5}  {'WR%':>4}  {'PnL($)':>8}  {'OOS PF':>7}  Verdict")
    print(f"  {'-'*70}")

    for rank, r in enumerate(results, 1):
        pf   = r["pf"]
        oos  = r["oos_pf"]
        pf_s  = f"{pf:.3f}"  if pf  != float("inf") else "   Inf"
        oos_s = f"{oos:.3f}" if oos != float("inf") else "   Inf"
        v = _verdict(r["tc"], pf, r["dd"], oos)
        print(
            f"  {rank:<2}  {r['name']:<22}  {r['tc']:>4}  {pf_s:>6}  {r['dd']:>4.1f}%"
            f"  {r['wr']:>3.0f}%  ${r['pnl']:>+7.0f}  {oos_s:>7}  {v}"
        )

    # ── Top-3 yearly breakdown ────────────────────────────────────────────────
    candidates = [r for r in results if r["tc"] >= 5 and r["pf"] >= 1.0][:3]
    if candidates:
        print(f"\n{'='*72}")
        print("  TOP-3 YEARLY BREAKDOWN  (year / P&L / return% / bar-chart)")
        print(f"{'='*72}")
        for r in candidates:
            res: BacktestResult = r["result"]
            v = _verdict(r["tc"], r["pf"], r["dd"], r["oos_pf"])
            print(f"\n  {r['name']}  [PF={r['pf']:.3f}  DD={r['dd']:.1f}%  TC={r['tc']}  {v}]")
            yr = res.yearly_returns()
            for year, pnl_y in yr.items():
                pct = float(pnl_y / Decimal("5000") * 100)
                bar_w = min(40, max(1, int(abs(pct) * 1.5)))
                bar = ("█" * bar_w if pct >= 0 else "░" * bar_w)
                print(f"    {year}: ${pnl_y:>+8.2f}  ({pct:>+5.1f}%)  {bar}")

    # ── Final recommendation ──────────────────────────────────────────────────
    print(f"\n{'='*72}")
    winner = next((r for r in results if r["tc"] >= 5 and r["pf"] >= 1.0), None)
    if winner is None:
        print("  RECOMMENDATION: None — no strategy meets minimum criteria.")
    else:
        v = _verdict(winner["tc"], winner["pf"], winner["dd"], winner["oos_pf"])
        print(f"  WINNER:  {winner['name']}")
        print(f"  IS PF={winner['pf']:.3f}  OOS PF={winner['oos_pf']:.3f}  "
              f"DD={winner['dd']:.1f}%  TC={winner['tc']}  WR={winner['wr']:.0f}%")
        print(f"  VERDICT: {v}")
        if v == "PLATINUM":
            print("  ACTION:  Real Capital Candidate — validate with BT-7 (live demo + costs)")
        elif v == "GOLD":
            print("  ACTION:  Founder Demo Pilot — run BT-7 with $0.70/trade costs")
        elif v == "SILVER":
            print("  ACTION:  Demo Only — needs more trades, run Phase D parameter tuning")
        elif v == "OVERFIT":
            print("  ACTION:  Rejected — IS looks good but OOS fails, curve-fit concern")
        else:
            print("  ACTION:  Continue Phase D tuning on top-3 candidates")
    print(f"{'='*72}\n")


if __name__ == "__main__":
    main()
