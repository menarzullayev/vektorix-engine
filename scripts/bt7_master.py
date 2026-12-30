#!/usr/bin/env python3
"""BT-7 Master Script — full research program, one MT5 session.

Phases:
  A — Position Sizing      (FixedLot, FixedFractional, VolTarget, Kelly)
  B — Portfolio            (ATR/EMA only, Keltner only, 2-strat, 3-strat)
  C — Regime Detection     (ADX filter: always-on vs trending-only)
  D — Dynamic Exposure     (covered by portfolio multi-strategy in Phase B)
  E — Reality Check        (cost scenarios: zero/optimistic/realistic/pessimistic/crisis)

Plus:
  Risk of Ruin — Monte Carlo bootstrap on ATR/EMA trade distribution

Success criteria:
  GREEN:    PF > 1.8, DD < 10%, TC > 100, OOS_PF > 1.5
  GOLD:     PF > 2.0, DD < 8%,  ETA < 12mo
  PLATINUM: PF > 2.5, DD < 8%,  ETA <  6mo
"""

from __future__ import annotations

import contextlib
import math
import random
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import NamedTuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    _REPO: Path | None = Path(__file__).resolve().parents[1]
except IndexError:
    _REPO = None

if _REPO is not None:
    for p in [str(_REPO), str(_REPO / "legacy-trade" / "src")]:
        if p not in sys.path:
            sys.path.insert(0, p)


# ── helpers ──────────────────────────────────────────────────────────────────

def _run_bt(runner_cls, strategy, bars, xauusd, risk_params, initial_balance,
            contract_size, cost_per_trade=Decimal("0"), position_sizer=None):
    from vektorix.backtest.runner import LEGACY_BT1_FILLS

    tmp = Path(tempfile.gettempdir()) / f"bt7_{uuid.uuid4().hex[:8]}.sqlite"
    try:
        r = runner_cls(
            fills=LEGACY_BT1_FILLS,
            db_path=tmp,
            instrument=xauusd,
            risk_params=risk_params,
            initial_balance=initial_balance,
            strategy=strategy,
            bars=bars,
            contract_size=contract_size,
            cost_per_trade=cost_per_trade,
            position_sizer=position_sizer,
        )
        return r.run()
    finally:
        with contextlib.suppress(Exception):
            tmp.unlink(missing_ok=True)


def _cagr(initial: Decimal, total_pnl: Decimal, years: float) -> float:
    final = float(initial + total_pnl)
    init  = float(initial)
    if init <= 0 or final <= 0 or years <= 0:
        return 0.0
    return ((final / init) ** (1.0 / years) - 1.0) * 100.0


def _eta(initial: Decimal, goal: Decimal, total_pnl: Decimal, years: float) -> str:
    """Months to goal.  For fractional sizing uses CAGR compounding."""
    ann = float(total_pnl) / years
    if ann <= 0:
        return "never"
    needed = float(goal - initial)
    cagr_rate = _cagr(initial, total_pnl, years) / 100.0
    if cagr_rate > 0:
        mo = math.log(float(goal / initial)) / math.log(1 + cagr_rate) * 12
    else:
        mo = needed / ann * 12
    return f"{mo:.0f}mo"


def _verdict(tc: int, pf: float, dd: float, oos_pf: float, eta_mo: float) -> str:
    if tc < 5:
        return "INSUFF"
    if pf < 1.0:
        return "REJECT"
    if oos_pf < 1.0:
        return "OVERFIT"
    if pf >= 2.5 and dd <= 8.0 and eta_mo <= 6:
        return "PLATINUM"
    if pf >= 2.0 and dd <= 8.0 and eta_mo <= 12:
        return "GOLD"
    if pf >= 1.8 and dd <= 10.0 and tc >= 100 and oos_pf >= 1.5:
        return "GREEN"
    if pf >= 1.3 and dd <= 15.0:
        return "SILVER"
    return "WEAK"


def _eta_months(initial: Decimal, goal: Decimal, total_pnl: Decimal, years: float) -> float:
    ann = float(total_pnl) / years
    if ann <= 0:
        return float("inf")
    cagr_rate = _cagr(initial, total_pnl, years) / 100.0
    if cagr_rate > 0:
        return math.log(float(goal / initial)) / math.log(1 + cagr_rate) * 12
    return float(goal - initial) / ann * 12


# ── portfolio helpers ─────────────────────────────────────────────────────────

class _PortfolioStats(NamedTuple):
    tc: int
    pf: float
    dd: float
    pnl: float
    ann: float


def _portfolio_merge(results, weights, initial: Decimal, years: float) -> _PortfolioStats:
    """Merge independently-run strategy results into a combined equity curve."""
    from decimal import Decimal as D

    all_trades = []
    for res, w in zip(results, weights):
        for t in res.trades:
            all_trades.append((t.close_ts.value, t.raw_pnl * D(str(w))))

    all_trades.sort(key=lambda x: x[0])

    equity = float(initial)
    peak   = equity
    max_dd = 0.0
    gp = gl = 0.0
    for _, pnl in all_trades:
        pnl_f = float(pnl)
        equity += pnl_f
        if equity > peak:
            peak = equity
        dd = (peak - equity) / float(initial) * 100.0
        if dd > max_dd:
            max_dd = dd
        if pnl_f > 0:
            gp += pnl_f
        else:
            gl += abs(pnl_f)

    pf  = gp / gl if gl > 0 else float("inf")
    pnl = sum(float(p) for _, p in all_trades)
    ann = pnl / years

    return _PortfolioStats(
        tc  = len(all_trades),
        pf  = pf,
        dd  = max_dd,
        pnl = pnl,
        ann = ann,
    )


# ── risk of ruin ─────────────────────────────────────────────────────────────

def _risk_of_ruin(trades, initial: float, ruin_level: float,
                  n_sims: int = 10_000, seed: int = 42) -> float:
    """Bootstrap Monte Carlo risk of ruin.

    Args:
        trades:     list of raw_pnl floats from IS backtest
        initial:    starting balance
        ruin_level: if equity drops below this, it's ruin
        n_sims:     number of Monte Carlo paths
        seed:       RNG seed for reproducibility

    Returns:
        probability (0..1) of ruin over n_trades bootstrap paths
    """
    if not trades:
        return 0.0
    rng = random.Random(seed)
    n_trades = len(trades)
    ruin_count = 0
    for _ in range(n_sims):
        equity = initial
        # Sample n_trades with replacement
        path = rng.choices(trades, k=n_trades)
        for pnl in path:
            equity += pnl
            if equity <= ruin_level:
                ruin_count += 1
                break
    return ruin_count / n_sims


# ── main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    try:
        import MetaTrader5 as mt5
    except ImportError:
        print("ERROR: MetaTrader5 not installed")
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
    from vektorix.backtest.position_sizers import (
        FixedFractional,
        FixedLot,
        KellyFraction,
        VolatilityTarget,
    )
    from vektorix.backtest.regime import RegimeFilter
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

    xauusd           = Instrument("XAUUSD")
    initial_balance  = Money(Decimal("5000"), _USD)
    contract_size    = Decimal("100")
    GOAL             = Decimal("6000")
    YEARS            = Decimal("6")
    IS_YEARS         = 6.0
    OOS_PREFIX       = 200

    risk_params = RiskParameters(
        total_exposure_cap=Money(Decimal("50000"), _USD),
        margin_floor=Decimal("0"),
        daily_loss_limit=Money(Decimal("2000"), _USD),
        drawdown_limit=Decimal("0.50"),
        max_position_size=Quantity(Decimal("10.0")),
    )

    start_dt = datetime(2020, 1, 1, tzinfo=UTC)
    end_dt   = datetime(2025, 12, 31, tzinfo=UTC)
    oos_dt   = datetime(2024, 1, 1, tzinfo=UTC)

    print(f"\n{'='*72}")
    print("  BT-7 MASTER — XAUUSD H1 2020-2025")
    print(f"  Phases A / B / C / E + Risk of Ruin")
    print(f"{'='*72}\n")

    fetcher = Mt5HistoricalFetcher(mt5)
    print("Fetching XAUUSD H1 2020-2025 ...")
    h1_bars = fetcher.fetch(xauusd, Timeframe.H1, Timestamp(start_dt), Timestamp(end_dt))
    mt5.shutdown()
    print(f"  {len(h1_bars):,} bars [{h1_bars[0].timestamp.value.date()} → "
          f"{h1_bars[-1].timestamp.value.date()}]")

    oos_idx  = next((i for i, b in enumerate(h1_bars) if b.timestamp.value >= oos_dt), len(h1_bars))
    oos_bars = h1_bars[max(0, oos_idx - OOS_PREFIX):]
    print(f"  OOS: {len(oos_bars):,} bars (+ {OOS_PREFIX}-bar warmup from 2023)\n")

    sid = StrategyInstanceId

    def _strat_atr(lot=None, **kw):
        return ATREMAAdapter(xauusd, sid("atr"), lot_size=lot or Quantity(Decimal("0.01")),
                             expansion_ratio=1.1, stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60, **kw)

    def _strat_kelt(lot=None, mult=2.5, **kw):
        return KeltnerBreakoutAdapter(xauusd, sid("klt"), lot_size=lot or Quantity(Decimal("0.01")),
                                      ema_period=20, kelt_period=10, kelt_mult=mult,
                                      stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60, **kw)

    def _strat_roc(lot=None, **kw):
        return MomentumROCAdapter(xauusd, sid("roc"), lot_size=lot or Quantity(Decimal("0.01")),
                                  fast_period=10, slow_period=50, fast_thr=0.5, slow_thr=0.2,
                                  stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60, **kw)

    def rb(name, strategy, bars, sizer=None, cost=Decimal("0")):
        """Run one backtest, return result dict."""
        sys.stdout.write(f"  {name:<38} running...\r")
        sys.stdout.flush()
        r = _run_bt(BacktestRunner, strategy, bars, xauusd, risk_params,
                    initial_balance, contract_size, cost_per_trade=cost,
                    position_sizer=sizer)
        pf  = float(r.profit_factor) if r.profit_factor != Decimal("Inf") else float("inf")
        dd  = float(r.max_drawdown_pct)
        pnl = float(r.total_raw_pnl)
        tc  = r.trade_count
        wr  = float(r.win_rate) * 100
        return dict(name=name, tc=tc, pf=pf, dd=dd, wr=wr, pnl=pnl, result=r)

    # ══════════════════════════════════════════════════════════════════════════
    # PHASE A — Position Sizing
    # ══════════════════════════════════════════════════════════════════════════

    print(f"{'─'*72}")
    print("  PHASE A — Position Sizing  (ATR/EMA strategy, 2020-2025)")
    print(f"{'─'*72}")
    hdr = f"  {'Config':<26} {'TC':>4} {'IS PF':>6} {'DD%':>5} {'CAGR%':>6} {'Ann$':>7} {'OOS PF':>7} {'→$6k'}"
    print(hdr)
    print(f"  {'-'*70}")

    # Kelly params derived from BT-6: WR=47.1%, empirical RR=2.558
    _WIN_RATE = 0.471
    _AVG_RR   = 2.558

    sizers_a = [
        ("Fixed 0.01",       FixedLot(Decimal("0.01"))),
        ("Fixed 0.02",       FixedLot(Decimal("0.02"))),
        ("Fixed 0.03",       FixedLot(Decimal("0.03"))),
        ("Fixed 0.04",       FixedLot(Decimal("0.04"))),
        ("Fixed 0.05",       FixedLot(Decimal("0.05"))),
        ("Frac 1.0%",        FixedFractional(1.0, contract_size)),
        ("Frac 1.5%",        FixedFractional(1.5, contract_size)),
        ("Frac 2.0%",        FixedFractional(2.0, contract_size)),
        ("VolTgt 15%/yr",    VolatilityTarget(15.0, contract_size)),
        ("VolTgt 25%/yr",    VolatilityTarget(25.0, contract_size)),
        ("Kelly 0.25x",      KellyFraction(_WIN_RATE, _AVG_RR, 0.25, contract_size, max_risk_pct=2.5)),
        ("Kelly 0.50x",      KellyFraction(_WIN_RATE, _AVG_RR, 0.50, contract_size, max_risk_pct=3.5)),
    ]

    phase_a_results = []
    best_a = None

    for name, sizer in sizers_a:
        r_is  = rb(f"A {name}", _strat_atr(), h1_bars, sizer)
        r_oos = rb(f"A {name} OOS", _strat_atr(), oos_bars, sizer)
        pf   = r_is["pf"]
        oos  = r_oos["pf"]
        dd   = r_is["dd"]
        pnl  = r_is["pnl"]
        tc   = r_is["tc"]
        cagr = _cagr(initial_balance.amount, Decimal(str(pnl)), IS_YEARS)
        ann  = pnl / IS_YEARS
        eta  = _eta(initial_balance.amount, GOAL, Decimal(str(pnl)), IS_YEARS)
        eta_mo = _eta_months(initial_balance.amount, GOAL, Decimal(str(pnl)), IS_YEARS)
        pf_s  = f"{pf:.3f}" if pf != float("inf") else "  Inf"
        oos_s = f"{oos:.3f}" if oos != float("inf") else "  Inf"
        print(f"  {name:<26} {tc:>4} {pf_s:>6} {dd:>4.1f}% {cagr:>+5.1f}% "
              f"${ann:>6.0f} {oos_s:>7}  {eta}")
        row = dict(name=name, sizer=sizer, tc=tc, pf=pf, dd=dd, cagr=cagr,
                   ann=ann, oos=oos, eta=eta, eta_mo=eta_mo, pnl=pnl,
                   r_is=r_is["result"])
        phase_a_results.append(row)
        if best_a is None or (dd < 10.0 and oos > 1.3 and ann > best_a["ann"]):
            best_a = row

    print()

    # ══════════════════════════════════════════════════════════════════════════
    # PHASE B — Portfolio Construction
    # ══════════════════════════════════════════════════════════════════════════

    print(f"{'─'*72}")
    print("  PHASE B — Portfolio Construction  (analytical merge)")
    print(f"{'─'*72}")

    # Run each strategy at 0.01 lot to get raw trade records
    # then scale by allocation weight when merging

    print("  Running base strategies for portfolio ...")
    _lot1 = Quantity(Decimal("0.01"))
    r_atr_is  = _run_bt(BacktestRunner, _strat_atr(_lot1),  h1_bars, xauusd, risk_params,
                         initial_balance, contract_size)
    r_kelt_is = _run_bt(BacktestRunner, _strat_kelt(_lot1), h1_bars, xauusd, risk_params,
                         initial_balance, contract_size)
    r_roc_is  = _run_bt(BacktestRunner, _strat_roc(_lot1),  h1_bars, xauusd, risk_params,
                         initial_balance, contract_size)
    r_atr_oos  = _run_bt(BacktestRunner, _strat_atr(_lot1),  oos_bars, xauusd, risk_params,
                          initial_balance, contract_size)
    r_kelt_oos = _run_bt(BacktestRunner, _strat_kelt(_lot1), oos_bars, xauusd, risk_params,
                          initial_balance, contract_size)
    r_roc_oos  = _run_bt(BacktestRunner, _strat_roc(_lot1),  oos_bars, xauusd, risk_params,
                          initial_balance, contract_size)

    # Scale factor: 0.01 lot baseline, target = 0.03 lot equivalent
    # Portfolio total notional = same as single 0.03 lot

    # Weights: scale so combined PnL = equivalent risk budget
    # Equal weight: n strategies × (0.03/n) lot each
    # Risk parity: weight inversely proportional to DD%

    def _dd_w(dd_list):
        """Inverse-DD risk parity weights (sum=1)."""
        inv = [1.0 / max(d, 0.001) for d in dd_list]
        total = sum(inv)
        return [x / total for x in inv]

    dd_atr  = float(r_atr_is.max_drawdown_pct)
    dd_kelt = float(r_kelt_is.max_drawdown_pct)
    dd_roc  = float(r_roc_is.max_drawdown_pct)

    # Scale: multiply raw 0.01-lot PnL by target_lot / 0.01
    TARGET_LOT = 3.0  # 0.03 lot equivalent total
    N2 = 2.0          # 2 strategies → 0.015 each
    N3 = 3.0          # 3 strategies → 0.010 each

    portfolios_b = [
        # (name, results_is, weights_is, results_oos, weights_oos)
        ("ATR/EMA only (0.03)",
         [r_atr_is],  [TARGET_LOT],
         [r_atr_oos], [TARGET_LOT]),
        ("Keltner only (0.03)",
         [r_kelt_is],  [TARGET_LOT],
         [r_kelt_oos], [TARGET_LOT]),
        ("ATR+Kelt equal (0.015+0.015)",
         [r_atr_is, r_kelt_is],  [TARGET_LOT/N2, TARGET_LOT/N2],
         [r_atr_oos, r_kelt_oos], [TARGET_LOT/N2, TARGET_LOT/N2]),
        ("ATR+Kelt risk-parity",
         [r_atr_is, r_kelt_is],
         [w * TARGET_LOT for w in _dd_w([dd_atr, dd_kelt])],
         [r_atr_oos, r_kelt_oos],
         [w * TARGET_LOT for w in _dd_w([dd_atr, dd_kelt])]),
        ("ATR+Kelt+ROC equal (0.01 each)",
         [r_atr_is, r_kelt_is, r_roc_is],   [TARGET_LOT/N3]*3,
         [r_atr_oos, r_kelt_oos, r_roc_oos], [TARGET_LOT/N3]*3),
        ("ATR+Kelt+ROC risk-parity",
         [r_atr_is, r_kelt_is, r_roc_is],
         [w * TARGET_LOT for w in _dd_w([dd_atr, dd_kelt, dd_roc])],
         [r_atr_oos, r_kelt_oos, r_roc_oos],
         [w * TARGET_LOT for w in _dd_w([dd_atr, dd_kelt, dd_roc])]),
    ]

    hdr_b = (f"  {'Portfolio':<36} {'TC':>4} {'IS PF':>6} {'DD%':>5} "
             f"{'Ann$':>7} {'OOS PF':>7} {'→$6k'}")
    print(hdr_b)
    print(f"  {'-'*72}")

    best_b = None
    phase_b_results = []

    for name, ris, wis, roos, woos in portfolios_b:
        s_is  = _portfolio_merge(ris,  wis,  initial_balance.amount, IS_YEARS)
        s_oos = _portfolio_merge(roos, woos, initial_balance.amount, 2.0)
        pf  = s_is.pf
        dd  = s_is.dd
        ann = s_is.ann
        tc  = s_is.tc
        oos = s_oos.pf
        eta = _eta(initial_balance.amount, GOAL, Decimal(str(s_is.pnl)), IS_YEARS)
        eta_mo = _eta_months(initial_balance.amount, GOAL, Decimal(str(s_is.pnl)), IS_YEARS)
        pf_s  = f"{pf:.3f}" if pf != float("inf") else "  Inf"
        oos_s = f"{oos:.3f}" if oos != float("inf") else "  Inf"
        print(f"  {name:<36} {tc:>4} {pf_s:>6} {dd:>4.1f}% "
              f"${ann:>6.0f} {oos_s:>7}  {eta}")
        row = dict(name=name, tc=tc, pf=pf, dd=dd, ann=ann, oos=oos,
                   eta=eta, eta_mo=eta_mo)
        phase_b_results.append(row)
        if best_b is None or (dd < 10.0 and oos > 1.3 and ann > best_b["ann"]):
            best_b = row

    print()

    # ══════════════════════════════════════════════════════════════════════════
    # PHASE C — Regime Detection (ADX filter)
    # ══════════════════════════════════════════════════════════════════════════

    print(f"{'─'*72}")
    print("  PHASE C — Regime Detection  (ADX filter on top strategies)")
    print(f"{'─'*72}")

    lot_c = Quantity(Decimal("0.03"))

    regime_configs = [
        ("ATR/EMA  always-on",    _strat_atr(lot_c), None),
        ("ATR/EMA  ADX>20",       RegimeFilter(_strat_atr(lot_c), adx_threshold=20.0), None),
        ("ATR/EMA  ADX>25",       RegimeFilter(_strat_atr(lot_c), adx_threshold=25.0), None),
        ("ATR/EMA  ADX>30",       RegimeFilter(_strat_atr(lot_c), adx_threshold=30.0), None),
        ("Keltner  always-on",    _strat_kelt(lot_c), None),
        ("Keltner  ADX>25",       RegimeFilter(_strat_kelt(lot_c), adx_threshold=25.0), None),
    ]

    hdr_c = (f"  {'Config':<32} {'TC':>4} {'IS PF':>6} {'DD%':>5} "
             f"{'Ann$':>7} {'OOS PF':>7} {'→$6k'}")
    print(hdr_c)
    print(f"  {'-'*68}")

    best_c = None
    phase_c_results = []

    for name, strat_is, _ in regime_configs:
        strat_oos_cls = type(strat_is)  # just re-instantiate below
        # Build matching OOS strategy
        if "ADX>20" in name:
            threshold = 20.0
        elif "ADX>25" in name:
            threshold = 25.0
        elif "ADX>30" in name:
            threshold = 30.0
        else:
            threshold = None

        if "ATR/EMA" in name:
            base_oos = _strat_atr(lot_c)
        else:
            base_oos = _strat_kelt(lot_c)

        strat_oos = RegimeFilter(base_oos, adx_threshold=threshold) if threshold else base_oos

        r_is  = rb(f"C {name}", strat_is,  h1_bars)
        r_oos = rb(f"C {name} OOS", strat_oos, oos_bars)
        pf   = r_is["pf"]
        oos  = r_oos["pf"]
        dd   = r_is["dd"]
        pnl  = r_is["pnl"]
        tc   = r_is["tc"]
        ann  = pnl / IS_YEARS
        eta  = _eta(initial_balance.amount, GOAL, Decimal(str(pnl)), IS_YEARS)
        eta_mo = _eta_months(initial_balance.amount, GOAL, Decimal(str(pnl)), IS_YEARS)
        pf_s  = f"{pf:.3f}" if pf != float("inf") else "  Inf"
        oos_s = f"{oos:.3f}" if oos != float("inf") else "  Inf"
        print(f"  {name:<32} {tc:>4} {pf_s:>6} {dd:>4.1f}% "
              f"${ann:>6.0f} {oos_s:>7}  {eta}")
        row = dict(name=name, tc=tc, pf=pf, dd=dd, ann=ann, oos=oos,
                   eta=eta, eta_mo=eta_mo)
        phase_c_results.append(row)
        if best_c is None or (dd < 10.0 and oos > 1.3 and pf > best_c["pf"]):
            best_c = row

    print()

    # ══════════════════════════════════════════════════════════════════════════
    # PHASE E — Reality Check (costs)
    # ══════════════════════════════════════════════════════════════════════════

    print(f"{'─'*72}")
    print("  PHASE E — Reality Check  (ATR/EMA at optimal lot from Phase A)")
    print(f"{'─'*72}")

    # Use Phase A best config for the reality check
    best_lot_a = best_a["sizer"] if best_a else FixedLot(Decimal("0.03"))

    cost_scenarios = [
        ("Zero cost  (theoretical)",    Decimal("0")),
        ("Optimistic ($0.35/trade)",     Decimal("0.35")),
        ("Realistic  ($1.40/trade)",     Decimal("1.40")),
        ("Pessimistic ($3.00/trade)",    Decimal("3.00")),
        ("Crisis     ($5.00/trade)",     Decimal("5.00")),
    ]

    hdr_e = (f"  {'Scenario':<30} {'TC':>4} {'Net PF':>7} {'DD%':>5} "
             f"{'Net Ret%':>8} {'Ann$':>7} {'OOS PF':>7} {'→$6k'}")
    print(hdr_e)
    print(f"  {'-'*72}")

    best_e = None
    phase_e_results = []

    for name, cost in cost_scenarios:
        r_is  = rb(f"E {name}", _strat_atr(), h1_bars,  best_lot_a, cost)
        r_oos = rb(f"E {name} OOS", _strat_atr(), oos_bars, best_lot_a, cost)
        pf   = r_is["pf"]
        oos  = r_oos["pf"]
        dd   = r_is["dd"]
        pnl  = r_is["pnl"]
        tc   = r_is["tc"]
        ret  = pnl / float(initial_balance.amount) * 100.0
        ann  = pnl / IS_YEARS
        eta  = _eta(initial_balance.amount, GOAL, Decimal(str(pnl)), IS_YEARS)
        eta_mo = _eta_months(initial_balance.amount, GOAL, Decimal(str(pnl)), IS_YEARS)
        pf_s  = f"{pf:.3f}" if pf != float("inf") else "  Inf"
        oos_s = f"{oos:.3f}" if oos != float("inf") else "  Inf"
        print(f"  {name:<30} {tc:>4} {pf_s:>7} {dd:>4.1f}% {ret:>+7.1f}% "
              f"${ann:>6.0f} {oos_s:>7}  {eta}")
        row = dict(name=name, cost=float(cost), tc=tc, pf=pf, dd=dd,
                   pnl=pnl, ann=ann, oos=oos, eta=eta, eta_mo=eta_mo)
        phase_e_results.append(row)
        if pf >= 1.5 and dd < 10.0:
            best_e = row

    print()

    # ══════════════════════════════════════════════════════════════════════════
    # RISK OF RUIN — Monte Carlo bootstrap
    # ══════════════════════════════════════════════════════════════════════════

    print(f"{'─'*72}")
    print("  RISK OF RUIN — Monte Carlo (ATR/EMA, realistic cost $1.40, 10,000 sims)")
    print(f"{'─'*72}")

    # Get trade PnL list from ATR/EMA at realistic cost
    realistic_idx = next((i for i, r in enumerate(phase_e_results)
                          if "Realistic" in r["name"]), 2)
    _re_cost = Decimal("1.40")
    ror_result = rb("RoR base", _strat_atr(), h1_bars, best_lot_a, _re_cost)
    trade_pnls = [float(t.raw_pnl) for t in ror_result["result"].trades]

    ruin_25pct  = float(initial_balance.amount) * 0.75   # 25% DD → ruin
    ruin_50pct  = float(initial_balance.amount) * 0.50   # 50% DD → catastrophic
    ruin_10pct  = float(initial_balance.amount) * 0.90   # 10% DD limit breach

    r_10  = _risk_of_ruin(trade_pnls, float(initial_balance.amount), ruin_10pct)
    r_25  = _risk_of_ruin(trade_pnls, float(initial_balance.amount), ruin_25pct)
    r_50  = _risk_of_ruin(trade_pnls, float(initial_balance.amount), ruin_50pct)

    print(f"  Based on {len(trade_pnls)} IS trades, 10,000 bootstrap simulations")
    print(f"  DD > 10%  (equity < $4,500):  {r_10*100:.2f}%")
    print(f"  DD > 25%  (equity < $3,750):  {r_25*100:.4f}%")
    print(f"  DD > 50%  (equity < $2,500):  {r_50*100:.5f}%")
    print()

    # ══════════════════════════════════════════════════════════════════════════
    # FINAL REPORT
    # ══════════════════════════════════════════════════════════════════════════

    print(f"\n{'='*72}")
    print("  BT-7 FINAL REPORT")
    print(f"{'='*72}")

    # Phase A best
    if best_a:
        eta_mo = best_a["eta_mo"]
        vdict = _verdict(best_a["tc"], best_a["pf"], best_a["dd"], best_a["oos"], eta_mo)
        print(f"\n  BEST POSITION SIZING (Phase A):")
        print(f"  {best_a['name']}")
        print(f"  TC={best_a['tc']}  PF={best_a['pf']:.3f}  DD={best_a['dd']:.1f}%  "
              f"CAGR={best_a['cagr']:+.1f}%  Ann=${best_a['ann']:.0f}  "
              f"OOS={best_a['oos']:.3f}  {best_a['eta']}  → {vdict}")

    # Phase B best
    if best_b:
        eta_mo = best_b["eta_mo"]
        vdict = _verdict(best_b["tc"], best_b["pf"], best_b["dd"], best_b["oos"], eta_mo)
        print(f"\n  BEST PORTFOLIO (Phase B):")
        print(f"  {best_b['name']}")
        print(f"  TC={best_b['tc']}  PF={best_b['pf']:.3f}  DD={best_b['dd']:.1f}%  "
              f"Ann=${best_b['ann']:.0f}  OOS={best_b['oos']:.3f}  "
              f"{best_b['eta']}  → {vdict}")

    # Phase C best
    if best_c:
        eta_mo = best_c["eta_mo"]
        vdict = _verdict(best_c["tc"], best_c["pf"], best_c["dd"], best_c["oos"], eta_mo)
        print(f"\n  BEST REGIME FILTER (Phase C):")
        print(f"  {best_c['name']}")
        print(f"  TC={best_c['tc']}  PF={best_c['pf']:.3f}  DD={best_c['dd']:.1f}%  "
              f"Ann=${best_c['ann']:.0f}  OOS={best_c['oos']:.3f}  "
              f"{best_c['eta']}  → {vdict}")

    # Phase E best
    if best_e:
        vdict = _verdict(best_e["tc"], best_e["pf"], best_e["dd"], best_e["oos"],
                         best_e["eta_mo"])
        print(f"\n  BEST COST SCENARIO (Phase E) that passes DD<10% gate:")
        print(f"  {best_e['name']}")
        print(f"  TC={best_e['tc']}  Net PF={best_e['pf']:.3f}  DD={best_e['dd']:.1f}%  "
              f"Ann=${best_e['ann']:.0f}  OOS={best_e['oos']:.3f}  "
              f"{best_e['eta']}  → {vdict}")

    # Risk of ruin
    print(f"\n  RISK OF RUIN (Phase A best config, realistic costs):")
    print(f"  P(DD>10%) = {r_10*100:.2f}%   P(DD>25%) = {r_25*100:.4f}%   "
          f"P(DD>50%) = {r_50*100:.5f}%")

    # Overall recommendation
    print(f"\n{'─'*72}")
    print("  RECOMMENDATION: $5,000 → $6,000")
    print(f"{'─'*72}")

    candidates = sorted(
        [r for r in phase_a_results if r["dd"] < 10.0 and r["oos"] > 1.3],
        key=lambda x: x["ann"],
        reverse=True,
    )
    if candidates:
        rec = candidates[0]
        print(f"  PRIMARY:  {rec['name']}")
        print(f"  Ann=${rec['ann']:.0f}/yr  CAGR={rec['cagr']:+.1f}%  "
              f"DD={rec['dd']:.1f}%  {rec['eta']}")
        print(f"  OOS PF={rec['oos']:.3f}  TC={rec['tc']}  → VALIDATED")
    else:
        print("  No config meets DD<10% + OOS>1.3 criteria.")

    if phase_b_results:
        pb_cands = sorted(
            [r for r in phase_b_results if r["dd"] < 10.0 and r["oos"] > 1.3],
            key=lambda x: x["ann"], reverse=True
        )
        if pb_cands and pb_cands[0]["ann"] > (candidates[0]["ann"] if candidates else 0):
            print(f"\n  PORTFOLIO UPGRADE: {pb_cands[0]['name']}")
            print(f"  Ann=${pb_cands[0]['ann']:.0f}/yr  DD={pb_cands[0]['dd']:.1f}%  {pb_cands[0]['eta']}")

    print(f"{'='*72}\n")


if __name__ == "__main__":
    main()
