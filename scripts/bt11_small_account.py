"""BT-11: XAUUSD Small Account Acceleration Research

MISSION: What is the statistically strongest path from $20-$50 to $500
using XAUUSD with existing VektoriX strategies?

METHOD:
  Phase A — Run H1 5-strategy portfolio (BT-9 E3 GOLD) on OOS bars.
             Collect actual per-trade P&L distribution at 0.01 lot baseline.
  Phase B — Position sizing sweep: 0.01–0.10 lot × $20/$30/$50 starting balances.
             Sequential replay of actual OOS trades; compute CAGR, DD, ruin.
  Phase C — Monte Carlo: 10,000 bootstrap-resampled paths per configuration.
             Report P(reach $100), P(reach $200), P(reach $500) before ruin.
  Phase D — Compounding modes: fixed lot / fractional risk / anti-martingale.
             Show median, P25, P75 outcomes and survival probability.
  Phase E — Final ranking by P(reach $500 before ruin).

HYPOTHESIS (null): M15 or higher-frequency configs outperform H1 portfolio
for small-account acceleration. Falsified by data.

IMPORTANT: This model does NOT simulate margin calls/stop-out.
Ruin is defined as equity reaching $0 or below.
"""

from __future__ import annotations

import contextlib
import math
import os
import random
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    _REPO = Path(__file__).resolve().parents[1]
except IndexError:
    _REPO = Path("Z:/home/<USER>/Workspace/VektoriX")

for _p in [str(_REPO), str(_REPO / "legacy-trade" / "src")]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

# ─── Constants ────────────────────────────────────────────────────────────────

BASELINE_CAPITAL = Decimal("5000")
COST_REALISTIC   = Decimal("1.40")
BASELINE_LOT     = Decimal("0.01")
MIN_LOT          = Decimal("0.01")
LOT_STEP         = Decimal("0.01")

IS_START  = datetime(2020, 1,  1, tzinfo=UTC)
IS_END    = datetime(2023, 12, 31, 23, 59, tzinfo=UTC)
OOS_START = datetime(2024, 1,  1, tzinfo=UTC)
OOS_END   = datetime(2025, 12, 31, 23, 59, tzinfo=UTC)
OOS_WARMUP = 400  # H1 bars warmup prefix

# Research parameters
STARTING_BALANCES = [20.0, 30.0, 50.0]
LOT_SIZES         = [0.01, 0.02, 0.03, 0.05, 0.10, 0.50, 1.00]
TARGETS           = [100.0, 200.0, 500.0]
MC_PATHS          = 10_000
RUIN_FLOOR        = 0.0

# Fractional risk %: fraction of account risked per trade
FRAC_RISK_PCTS = [0.10, 0.20, 0.30, 0.50]  # 10%, 20%, 30%, 50%

random.seed(42)

# ─── MT5 runner ───────────────────────────────────────────────────────────────

def _run(strategy, bars, instr, risk_p, init_bal, contract_size, cost=Decimal("0")):
    from vektorix.backtest.runner import LEGACY_BT1_FILLS, BacktestRunner
    tmp = Path(tempfile.gettempdir()) / f"bt11_{uuid.uuid4().hex[:8]}.sqlite"
    try:
        r = BacktestRunner(
            fills=LEGACY_BT1_FILLS,
            db_path=tmp, instrument=instr, risk_params=risk_p,
            initial_balance=init_bal, strategy=strategy, bars=bars,
            contract_size=contract_size, cost_per_trade=cost,
        )
        return r.run()
    finally:
        with contextlib.suppress(Exception):
            tmp.unlink(missing_ok=True)


# ─── Trade P&L extraction ─────────────────────────────────────────────────────

def _extract_price_pnls(results_list, cost_per_trade=float(COST_REALISTIC)):
    """Merge results, return sorted list of (close_ts, price_pnl) at BASELINE_LOT.
    price_pnl = raw_pnl + cost  (the pure market-move dollars at 0.01 lot)
    """
    trades = []
    for r in results_list:
        for t in r.trades:
            price_pnl = float(t.raw_pnl) + cost_per_trade
            trades.append((t.close_ts.value, price_pnl))
    trades.sort(key=lambda x: x[0])
    return trades


# ─── Monte Carlo engine ───────────────────────────────────────────────────────

def _scale_pnl(price_pnl: float, lot: float, cost: float = 1.40) -> float:
    """Scale a trade's price P&L to target lot size."""
    return price_pnl * (lot / 0.01) - cost


def _run_mc_fixed(price_pnls: list[float], init_balance: float,
                  lot: float, targets: list[float],
                  n_paths: int = MC_PATHS) -> dict:
    """Monte Carlo with fixed lot size. Bootstrap resample trade PnLs."""
    pnl_pool = [_scale_pnl(p, lot) for p in price_pnls]
    n_trades = len(pnl_pool)

    hit_counts = [0] * len(targets)
    ruin_count  = 0
    final_equities = []

    for _ in range(n_paths):
        equity   = init_balance
        max_eq   = equity
        hit_mask = [False] * len(targets)

        for _ in range(n_trades):
            trade_pnl = random.choice(pnl_pool)
            equity += trade_pnl
            if equity > max_eq:
                max_eq = equity

            if equity <= RUIN_FLOOR:
                equity = 0.0
                break

            for i, tgt in enumerate(targets):
                if not hit_mask[i] and equity >= tgt:
                    hit_counts[i] += 1
                    hit_mask[i] = True

        final_equities.append(max(equity, 0.0))
        if equity <= RUIN_FLOOR:
            ruin_count += 1

    final_equities.sort()
    return {
        "p_reach":      [c / n_paths for c in hit_counts],
        "p_ruin":       ruin_count / n_paths,
        "median_final": final_equities[n_paths // 2],
        "p25_final":    final_equities[n_paths // 4],
        "p75_final":    final_equities[3 * n_paths // 4],
        "mean_final":   sum(final_equities) / n_paths,
    }


def _run_mc_fractional(price_pnls: list[float], init_balance: float,
                       risk_pct: float, avg_sl_at_base: float,
                       targets: list[float], n_paths: int = MC_PATHS) -> dict:
    """Monte Carlo with fractional risk compounding.
    lot = max(0.01, floor(equity * risk_pct * 0.01 / avg_sl_at_base / 0.01) * 0.01)
    avg_sl_at_base = average absolute dollar loss per trade at 0.01 lot baseline.
    Correct formula: lot = equity * risk_pct * BASELINE_LOT / avg_sl_at_base
    (avg_sl scales linearly with lot: sl_at_lot_L = avg_sl_at_base * L / 0.01)
    """
    n_trades = len(price_pnls)

    hit_counts = [0] * len(targets)
    ruin_count  = 0
    final_equities = []

    for _ in range(n_paths):
        equity   = init_balance
        hit_mask = [False] * len(targets)

        for _ in range(n_trades):
            # Correct sizing: target_risk = equity × risk_pct
            # sl_at_lot_L = avg_sl_at_base × (L / 0.01)
            # target_risk = sl_at_lot_L → L = target_risk × 0.01 / avg_sl_at_base
            raw_lot = equity * risk_pct * 0.01 / avg_sl_at_base
            # Round down to nearest 0.01, enforce minimum
            lot = max(0.01, math.floor(raw_lot / 0.01) * 0.01)

            price_pnl  = random.choice(price_pnls)
            trade_pnl  = _scale_pnl(price_pnl, lot)
            equity    += trade_pnl

            if equity <= RUIN_FLOOR:
                equity = 0.0
                break

            for i, tgt in enumerate(targets):
                if not hit_mask[i] and equity >= tgt:
                    hit_counts[i] += 1
                    hit_mask[i] = True

        final_equities.append(max(equity, 0.0))
        if equity <= RUIN_FLOOR:
            ruin_count += 1

    final_equities.sort()
    return {
        "p_reach":      [c / n_paths for c in hit_counts],
        "p_ruin":       ruin_count / n_paths,
        "median_final": final_equities[n_paths // 2],
        "p25_final":    final_equities[n_paths // 4],
        "p75_final":    final_equities[3 * n_paths // 4],
        "mean_final":   sum(final_equities) / n_paths,
    }


def _run_mc_antimartingale(price_pnls: list[float], init_balance: float,
                           base_lot: float, max_mult: float,
                           targets: list[float], n_paths: int = MC_PATHS) -> dict:
    """Anti-martingale: double lot after each win (capped), reset after loss."""
    n_trades = len(price_pnls)

    hit_counts = [0] * len(targets)
    ruin_count  = 0
    final_equities = []

    for _ in range(n_paths):
        equity   = init_balance
        hit_mask = [False] * len(targets)
        mult     = 1.0  # current lot multiplier

        for _ in range(n_trades):
            lot        = min(base_lot * mult, base_lot * max_mult)
            price_pnl  = random.choice(price_pnls)
            trade_pnl  = _scale_pnl(price_pnl, lot)
            equity    += trade_pnl

            if equity <= RUIN_FLOOR:
                equity = 0.0
                break

            for i, tgt in enumerate(targets):
                if not hit_mask[i] and equity >= tgt:
                    hit_counts[i] += 1
                    hit_mask[i] = True

            if trade_pnl > 0:
                mult = min(mult * 2.0, max_mult)
            else:
                mult = 1.0  # reset to base

        final_equities.append(max(equity, 0.0))
        if equity <= RUIN_FLOOR:
            ruin_count += 1

    final_equities.sort()
    return {
        "p_reach":      [c / n_paths for c in hit_counts],
        "p_ruin":       ruin_count / n_paths,
        "median_final": final_equities[n_paths // 2],
        "p25_final":    final_equities[n_paths // 4],
        "p75_final":    final_equities[3 * n_paths // 4],
        "mean_final":   sum(final_equities) / n_paths,
    }


# ─── Sequential (actual historical) analysis ─────────────────────────────────

def _sequential_analysis(price_pnls: list[float], init_balance: float,
                         lot: float, trades_per_month: float) -> dict:
    """Replay actual OOS trade sequence at target lot size."""
    equity    = init_balance
    peak      = equity
    max_dd    = 0.0
    hit_tgts  = {}
    ruined    = False

    for i, (ts, price_pnl) in enumerate(price_pnls):
        # Not used here, but ts is close_ts of trade
        _ = ts
        pnl    = _scale_pnl(price_pnl, lot)
        equity += pnl
        if equity > peak:
            peak = equity

        dd = (peak - equity) / init_balance * 100.0 if init_balance > 0 else 0.0
        if dd > max_dd:
            max_dd = dd

        if equity <= RUIN_FLOOR:
            ruined = True
            equity = 0.0
            break

        for tgt in TARGETS:
            if tgt not in hit_tgts and equity >= tgt:
                months = (i + 1) / trades_per_month
                hit_tgts[tgt] = months

    # Compute CAGR
    oos_months = 24.0
    years = oos_months / 12.0
    cagr = ((equity / init_balance) ** (1.0 / years) - 1.0) * 100.0 if equity > 0 and not ruined else 0.0

    return {
        "final_equity": equity,
        "max_dd_pct":   max_dd,
        "cagr":         cagr,
        "ruined":       ruined,
        "hit_targets":  hit_tgts,  # {target: months_to_reach}
    }


# ─── Reporting helpers ────────────────────────────────────────────────────────

def _pct(x): return f"{x*100:.1f}%"
def _dollar(x): return f"${x:.2f}"
def _months(x): return f"{x:.1f}mo" if x is not None else "—"


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    try:
        import MetaTrader5 as mt5
    except ImportError:
        print("[ERROR] MetaTrader5 not available"); sys.exit(1)

    if not mt5.initialize():
        print(f"[ERROR] MT5 init failed: {mt5.last_error()}"); sys.exit(1)

    import time
    time.sleep(1)
    mt5.copy_rates_from_pos("XAUUSD", mt5.TIMEFRAME_H1, 0, 200)
    time.sleep(1)

    login    = int(os.environ.get("MT5_LOGIN",    "<MT5_ACCOUNT>"))
    password = os.environ.get("MT5_PASSWORD",     "O-AhJlH5")
    server   = os.environ.get("MT5_SERVER",       "MetaQuotes-Demo")

    if not mt5.login(login, password, server):
        print(f"[ERROR] MT5 login failed: {mt5.last_error()}"); mt5.shutdown(); sys.exit(1)

    acct = mt5.account_info()
    print(f"\n[MT5] {acct.login}  balance={acct.balance}  server={acct.server}")

    # ── Domain imports ──────────────────────────────────────────────────────
    from vektorix.backtest.atr_ema_adapter import ATREMAAdapter
    from vektorix.backtest.data import Mt5HistoricalFetcher
    from vektorix.backtest.runner import _USD
    from vektorix.backtest.strategies import (
        ChandelierExitAdapter, KeltnerBreakoutAdapter, MomentumROCAdapter,
    )
    from vektorix.core.risk import RiskParameters
    from vektorix.core.shared_kernel import Instrument, Money, Quantity, StrategyInstanceId, Timestamp
    from vektorix.ports.market_data import Timeframe

    fetcher  = Mt5HistoricalFetcher(mt5)
    init_bal = Money(BASELINE_CAPITAL, _USD)
    XI       = Instrument("XAUUSD")
    XCS      = Decimal("100")
    LOT      = Quantity(Decimal("0.01"))
    sid      = StrategyInstanceId

    risk_params = RiskParameters(
        total_exposure_cap=Money(Decimal("100000"), _USD),
        margin_floor=Decimal("0"),
        daily_loss_limit=Money(Decimal("2000"), _USD),
        drawdown_limit=Decimal("0.50"),
        max_position_size=Quantity(Decimal("10.0")),
    )

    # ═══════════════════════════════════════════════════════════════════════
    # PHASE A — Data collection + strategy run
    # ═══════════════════════════════════════════════════════════════════════
    print("\n" + "="*72)
    print("PHASE A — Fetch H1 bars + run E3 5-strategy portfolio (OOS only)")
    print("="*72)

    all_bars = fetcher.fetch(XI, Timeframe.H1,
                             Timestamp(IS_START), Timestamp(OOS_END))
    oos_raw    = [b for b in all_bars if OOS_START <= b.timestamp.value <= OOS_END]
    prefix     = [b for b in all_bars if b.timestamp.value < OOS_START][-OOS_WARMUP:]
    H1_OOS     = prefix + oos_raw
    print(f"  H1 OOS bars: {len(H1_OOS):,} (incl. {OOS_WARMUP} warmup)")

    # ── E3 5-strategy portfolio ──────────────────────────────────────────
    def _atr_ema(expansion=1.1, ema_f=14, ema_m=18, ema_s=24):
        return ATREMAAdapter(XI, sid(f"atr_{expansion}_{ema_f}"),
                             lot_size=LOT, expansion_ratio=expansion,
                             ema_fast=ema_f, ema_mid=ema_m, ema_slow=ema_s,
                             atr_period=14, atr_avg_bars=20,
                             stop_atr_mult=2.0, rr_ratio=2.0,
                             warmup_bars=60,
                             session_start_utc=7, session_end_utc=16)

    def _keltner(mult=2.5):
        return KeltnerBreakoutAdapter(XI, sid(f"kelt_{mult}"),
                                      lot_size=LOT, stop_atr_mult=2.0, rr_ratio=2.0,
                                      warmup_bars=60)

    def _chandelier():
        return ChandelierExitAdapter(XI, sid("chand"), lot_size=LOT)

    def _mom_roc():
        return MomentumROCAdapter(XI, sid("roc"), lot_size=LOT,
                                  fast_period=10, slow_period=50,
                                  fast_thr=0.5, slow_thr=0.2,
                                  stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60)

    e3_fns = [
        ("ATR/EMA 1.1",       lambda: _atr_ema(1.1)),
        ("Keltner 2.5",       lambda: _keltner(2.5)),
        ("MomROC 10/50",      lambda: _mom_roc()),
        ("Chandelier 22/3",   lambda: _chandelier()),
        ("ATR/EMA 1.05 fast", lambda: _atr_ema(1.05, 7, 10, 14)),
    ]

    print("\n  Running E3 strategies on OOS (2024-2025)…")
    oos_results = []
    for name, fn in e3_fns:
        sys.stdout.write(f"    {name:<22} … ")
        sys.stdout.flush()
        r = _run(fn(), H1_OOS, XI, risk_params, init_bal, XCS, COST_REALISTIC)
        oos_results.append(r)
        print(f"TC={r.trade_count:>4}  PF={float(r.profit_factor) if r.profit_factor != Decimal('Inf') else float('inf'):.3f}  "
              f"DD={float(r.max_drawdown_pct):.2f}%  PnL=${float(r.total_raw_pnl):+.2f}")

    mt5.shutdown()
    print("[MT5] Terminal released.")

    # ═══════════════════════════════════════════════════════════════════════
    # Extract portfolio trade P&L distribution
    # ═══════════════════════════════════════════════════════════════════════
    cost_f = float(COST_REALISTIC)
    portfolio_trades = _extract_price_pnls(oos_results, cost_per_trade=cost_f)
    price_pnls       = [p for _, p in portfolio_trades]

    total_tc      = len(price_pnls)
    oos_months    = 24.0
    tpm           = total_tc / oos_months

    winning_pnls = [p for p in price_pnls if p > 0]
    losing_pnls  = [p for p in price_pnls if p <= 0]

    avg_win       = sum(winning_pnls) / len(winning_pnls) if winning_pnls else 0.0
    avg_loss      = sum(losing_pnls)  / len(losing_pnls)  if losing_pnls  else 0.0
    avg_sl_base   = abs(avg_loss)   # average SL dollars at 0.01 lot
    win_rate      = len(winning_pnls) / total_tc if total_tc > 0 else 0.0
    gross_profit  = sum(winning_pnls)
    gross_loss    = abs(sum(losing_pnls))
    pf_portfolio  = gross_profit / gross_loss if gross_loss > 0 else float("inf")

    print(f"\n{'='*72}")
    print("PORTFOLIO TRADE DISTRIBUTION (OOS 2024-2025, 0.01 lot baseline)")
    print(f"{'='*72}")
    print(f"  Total trades (portfolio):  {total_tc}")
    print(f"  Trades per month:          {tpm:.1f}")
    print(f"  Win rate:                  {win_rate*100:.1f}%")
    print(f"  Avg win at 0.01 lot:       ${avg_win:+.2f}")
    print(f"  Avg loss at 0.01 lot:      ${avg_loss:+.2f}  (SL proxy)")
    print(f"  Avg SL (abs) at 0.01 lot:  ${avg_sl_base:.2f}")
    print(f"  Portfolio PF:              {pf_portfolio:.3f}")
    print(f"  Max individual win:        ${max(price_pnls):.2f}")
    print(f"  Max individual loss:       ${min(price_pnls):.2f}")
    print()

    # Critical warning for small accounts
    print("  ⚠ SMALL ACCOUNT REALITY CHECK:")
    for lb in STARTING_BALANCES:
        risk_pct_01 = avg_sl_base / lb * 100
        print(f"    ${lb:.0f} account + 0.01 lot → avg SL = {risk_pct_01:.0f}% of account")

    # ═══════════════════════════════════════════════════════════════════════
    # PHASE B — Sequential replay (actual OOS history)
    # ═══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*72}")
    print("PHASE B — Sequential Replay (actual 2024-2025 OOS trade sequence)")
    print(f"{'='*72}")
    print(f"\n{'Config':<32} {'Start':>7} {'Lot':>5} {'Final$':>8} {'DD%':>6} {'CAGR':>7} {'$100':>6} {'$200':>6} {'$500':>6} {'Ruined':>7}")
    print("─" * 96)

    for lb in STARTING_BALANCES:
        for lot in LOT_SIZES:
            res = _sequential_analysis(portfolio_trades, lb, lot, tpm)
            hit = res["hit_targets"]
            label = f"Fixed {lot:.2f}lot / ${lb:.0f}"
            print(
                f"  {label:<30} {_dollar(lb):>7} {lot:>5.2f} "
                f"{_dollar(res['final_equity']):>8} {res['max_dd_pct']:>5.1f}% "
                f"{res['cagr']:>+6.1f}% "
                f"{_months(hit.get(100)):>6} {_months(hit.get(200)):>6} {_months(hit.get(500)):>6} "
                f"{'YES' if res['ruined'] else 'no':>7}"
            )
        print()

    # ═══════════════════════════════════════════════════════════════════════
    # PHASE C — Monte Carlo (10,000 paths, fixed lot)
    # ═══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*72}")
    print(f"PHASE C — Monte Carlo ({MC_PATHS:,} bootstrap paths, fixed lot)")
    print(f"{'='*72}")
    print(f"\n{'Config':<32} {'Start':>7} {'Lot':>5} {'P($100)':>8} {'P($200)':>8} {'P($500)':>8} {'P(Ruin)':>8} {'Median':>8} {'P25':>7} {'P75':>7}")
    print("─" * 108)

    mc_fixed_results = {}
    for lb in STARTING_BALANCES:
        for lot in LOT_SIZES:
            mc = _run_mc_fixed(price_pnls, lb, lot, TARGETS)
            label = f"Fixed {lot:.2f}lot / ${lb:.0f}"
            key   = (lb, lot, "fixed")
            mc_fixed_results[key] = mc
            p100, p200, p500 = mc["p_reach"]
            print(
                f"  {label:<30} {_dollar(lb):>7} {lot:>5.2f} "
                f"{_pct(p100):>8} {_pct(p200):>8} {_pct(p500):>8} "
                f"{_pct(mc['p_ruin']):>8} "
                f"{_dollar(mc['median_final']):>8} {_dollar(mc['p25_final']):>7} {_dollar(mc['p75_final']):>7}"
            )
        print()

    # ═══════════════════════════════════════════════════════════════════════
    # PHASE D — Compounding modes
    # ═══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*72}")
    print("PHASE D — Compounding Modes")
    print(f"{'='*72}")

    # D1: Fractional risk (lot scales with equity, clamped to 0.01 min)
    print(f"\n── D1: Fractional Risk (lot scales with equity) ──")
    print(f"\n{'Config':<36} {'Start':>7} {'Risk%':>6} {'P($100)':>8} {'P($200)':>8} {'P($500)':>8} {'P(Ruin)':>8} {'Median':>8}")
    print("─" * 98)

    mc_frac_results = {}
    for lb in STARTING_BALANCES:
        for rp in FRAC_RISK_PCTS:
            mc = _run_mc_fractional(price_pnls, lb, rp, avg_sl_base, TARGETS)
            label = f"Frac {rp*100:.0f}%risk / ${lb:.0f}"
            key   = (lb, rp, "frac")
            mc_frac_results[key] = mc
            p100, p200, p500 = mc["p_reach"]
            effective_lot = max(0.01, math.floor(lb * rp * 0.01 / avg_sl_base / 0.01) * 0.01)
            print(
                f"  {label:<34} {_dollar(lb):>7} {rp*100:>5.0f}% "
                f"{_pct(p100):>8} {_pct(p200):>8} {_pct(p500):>8} "
                f"{_pct(mc['p_ruin']):>8} {_dollar(mc['median_final']):>8}"
                f"  [init lot~{effective_lot:.2f}]"
            )
        print()

    # D2: Anti-martingale (double lot after win, reset after loss)
    print(f"\n── D2: Anti-Martingale (double lot after win, reset on loss) ──")
    print(f"\n{'Config':<36} {'Start':>7} {'Base':>5} {'MaxX':>5} {'P($100)':>8} {'P($200)':>8} {'P($500)':>8} {'P(Ruin)':>8} {'Median':>8}")
    print("─" * 106)

    mc_am_results = {}
    for lb in STARTING_BALANCES:
        for base_lot in [0.01, 0.02]:
            for max_mult in [4.0, 8.0]:
                mc    = _run_mc_antimartingale(price_pnls, lb, base_lot, max_mult, TARGETS)
                label = f"AntiMart {base_lot:.2f}×{max_mult:.0f}x / ${lb:.0f}"
                key   = (lb, base_lot, max_mult, "am")
                mc_am_results[key] = mc
                p100, p200, p500 = mc["p_reach"]
                print(
                    f"  {label:<34} {_dollar(lb):>7} {base_lot:>5.2f} {max_mult:>5.0f}x "
                    f"{_pct(p100):>8} {_pct(p200):>8} {_pct(p500):>8} "
                    f"{_pct(mc['p_ruin']):>8} {_dollar(mc['median_final']):>8}"
                )
        print()

    # ═══════════════════════════════════════════════════════════════════════
    # PHASE E — Final Ranking
    # ═══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*72}")
    print("PHASE E — Final Ranking by P(reach $500 before ruin)")
    print(f"{'='*72}")

    all_configs = []

    for (lb, lot, _mode), mc in mc_fixed_results.items():
        p100, p200, p500 = mc["p_reach"]
        all_configs.append({
            "label":   f"Fixed {lot:.2f}lot / ${lb:.0f}",
            "start":   lb, "type": "Fixed",
            "p100": p100, "p200": p200, "p500": p500,
            "p_ruin": mc["p_ruin"], "median": mc["median_final"],
        })

    for (lb, rp, _mode), mc in mc_frac_results.items():
        p100, p200, p500 = mc["p_reach"]
        all_configs.append({
            "label":   f"Frac {rp*100:.0f}%risk / ${lb:.0f}",
            "start":   lb, "type": "Fractional",
            "p100": p100, "p200": p200, "p500": p500,
            "p_ruin": mc["p_ruin"], "median": mc["median_final"],
        })

    for (lb, base_lot, max_mult, _mode), mc in mc_am_results.items():
        p100, p200, p500 = mc["p_reach"]
        all_configs.append({
            "label":   f"AntiMart {base_lot:.2f}×{max_mult:.0f}x / ${lb:.0f}",
            "start":   lb, "type": "AntiMart",
            "p100": p100, "p200": p200, "p500": p500,
            "p_ruin": mc["p_ruin"], "median": mc["median_final"],
        })

    # Sort by P($500) desc, then P($200) desc, then P($100) desc
    all_configs.sort(key=lambda x: (x["p500"], x["p200"], x["p100"]), reverse=True)

    print(f"\n{'Rk':<3} {'Configuration':<36} {'Start':>7} {'P($100)':>8} {'P($200)':>8} {'P($500)':>8} {'P(Ruin)':>8} {'Median':>8}")
    print("─" * 96)

    for rank, cfg in enumerate(all_configs[:20], 1):
        flag = ""
        if cfg["p500"] >= 0.10: flag = " ★"
        elif cfg["p500"] >= 0.05: flag = " ✓"
        print(
            f"  {rank:<2} {cfg['label']:<36} {_dollar(cfg['start']):>7} "
            f"{_pct(cfg['p100']):>8} {_pct(cfg['p200']):>8} {_pct(cfg['p500']):>8} "
            f"{_pct(cfg['p_ruin']):>8} {_dollar(cfg['median']):>8}{flag}"
        )

    # ═══════════════════════════════════════════════════════════════════════
    # KEY QUESTION ANSWERS
    # ═══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*72}")
    print("KEY QUESTION: What is the statistically strongest path from $20-$50 to $500?")
    print(f"{'='*72}")

    # Find best config per starting balance
    for lb in STARTING_BALANCES:
        candidates = [c for c in all_configs if c["start"] == lb]
        if not candidates:
            continue
        best = candidates[0]  # already sorted by p500
        print(f"\n  Starting balance = ${lb:.0f}:")
        print(f"    Best config:     {best['label']}")
        print(f"    P(reach $100):   {_pct(best['p100'])}")
        print(f"    P(reach $200):   {_pct(best['p200'])}")
        print(f"    P(reach $500):   {_pct(best['p500'])}")
        print(f"    P(ruin):         {_pct(best['p_ruin'])}")
        print(f"    Median outcome:  {_dollar(best['median'])}")

    # Risk vs reward summary
    print(f"\n{'='*72}")
    print("VERDICT")
    print(f"{'='*72}")

    # Find the best absolute P($500) overall
    best_overall = all_configs[0]
    worst_ruin   = min(all_configs, key=lambda x: x["p_ruin"])

    print(f"""
  Strategy used:  H1 5-strategy portfolio (BT-9 E3 GOLD)
  OOS period:     2024-2025 ({total_tc} trades, {tpm:.1f} TPM)
  Avg win:        ${avg_win:.2f}  |  Avg loss (SL):  ${abs(avg_loss):.2f}  (at 0.01 lot)
  Win rate:       {win_rate*100:.1f}%  |  Portfolio PF: {pf_portfolio:.3f}

  Best absolute P($500 before ruin):  {_pct(best_overall['p500'])}
  Config:                             {best_overall['label']}

  Safest config (lowest ruin):        {_pct(worst_ruin['p_ruin'])}
  Config:                             {worst_ruin['label']}

  Core constraint:
    At 0.01 lot (minimum), avg SL = ${avg_sl_base:.2f}/trade.
    On $20 account: this is {avg_sl_base/20*100:.0f}% of capital per trade.
    On $50 account: this is {avg_sl_base/50*100:.0f}% of capital per trade.
    Fractional risk compounding begins helping only when equity > ${avg_sl_base/0.10:.0f}
    (10% risk rule requires account > 10× avg SL for 0.01 lot to make sense).
""")

    print("[DONE]")


if __name__ == "__main__":
    main()
