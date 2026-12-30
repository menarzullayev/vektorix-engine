"""BT-9: Frequency Research — Find fastest statistically defensible path $5k → $6k.

MISSION: Increase trade frequency 10-20× while preserving positive expectancy.

TARGET:
  TC    ≥ 20 trades/month
  PF    >  1.3 after realistic costs
  DD    < 15%
  OOS validation mandatory

CANDIDATES (20+):
  Group A — XAUUSD timeframe variations (ATR/EMA state machine)
  Group B — Multi-symbol H1 (ATR/EMA on 5 additional instruments)
  Group C — Parameter variations (expansion ratio, EMA speed)
  Group D — Structural alternatives (Keltner, Chandelier, ROC, high-freq)
  Group E — Portfolio combinations (3-strat, 5-strat, multi-symbol)
  Group F — Regime-filtered strategies (ADX filter)
  Group G — Position management (partial exits)

HARD RULES:
  * IS = 2020-2023, OOS = 2024-2025
  * Reject PF < 1.0 after costs
  * Every claim backed by replay result
  * No look-ahead, no curve fitting
"""

from __future__ import annotations

import contextlib
import math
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
    _REPO = Path(__file__).resolve().parents[1]
except IndexError:
    _REPO = Path("Z:/home/<USER>/Workspace/VektoriX")

for _p in [str(_REPO), str(_REPO / "legacy-trade" / "src")]:
    if _p not in sys.path:
        sys.path.insert(0, _p)


# ── Constants ─────────────────────────────────────────────────────────────────

INITIAL_CAPITAL = Decimal("5000")
GOAL            = Decimal("6000")
COST_REALISTIC  = Decimal("1.40")   # round-trip, per trade

IS_START  = datetime(2020, 1,  1, tzinfo=UTC)
IS_END    = datetime(2023, 12, 31, 23, 59, tzinfo=UTC)
OOS_START = datetime(2024, 1,  1, tzinfo=UTC)
OOS_END   = datetime(2025, 12, 31, 23, 59, tzinfo=UTC)

OOS_WARMUP = 400   # bars prefix from IS for indicator warmup

# Target thresholds
TARGET_TC_MONTH = 20
TARGET_PF       = 1.3
TARGET_DD       = 15.0


# ── Runner wrapper ────────────────────────────────────────────────────────────

def _run(strategy, bars, instr, risk_p, init_bal, contract_size,
         cost=Decimal("0")):
    from vektorix.backtest.runner import LEGACY_BT1_FILLS, BacktestRunner
    tmp = Path(tempfile.gettempdir()) / f"bt9_{uuid.uuid4().hex[:8]}.sqlite"
    try:
        r = BacktestRunner(
            fills=LEGACY_BT1_FILLS,
            db_path=tmp,
            instrument=instr,
            risk_params=risk_p,
            initial_balance=init_bal,
            strategy=strategy,
            bars=bars,
            contract_size=contract_size,
            cost_per_trade=cost,
        )
        return r.run()
    finally:
        with contextlib.suppress(Exception):
            tmp.unlink(missing_ok=True)


def _pf(r) -> float:
    pf = r.profit_factor
    return float(pf) if pf != Decimal("Inf") else float("inf")


def _years(r) -> float:
    if not r.trades:
        return 1.0
    first = r.trades[0].open_ts.value
    last  = r.trades[-1].close_ts.value
    return max((last - first).total_seconds() / (365.25 * 86400), 1 / 12)


def _cagr(r) -> float:
    init  = float(r.initial_balance.amount)
    final = float(r.final_equity.amount)
    yrs   = _years(r)
    if init <= 0 or final <= 0 or yrs <= 0:
        return 0.0
    return ((final / init) ** (1.0 / yrs) - 1.0) * 100.0


def _tc_per_month(r) -> float:
    yrs = _years(r)
    return r.trade_count / (yrs * 12)


def _ann_pnl(r) -> float:
    return float(r.total_raw_pnl) / _years(r)


def _composite(r) -> float:
    """Composite: PF × ln(TC) / max(DD,1)  — instrument-agnostic ranking."""
    tc  = r.trade_count
    pf  = _pf(r)
    dd  = float(r.max_drawdown_pct)
    if tc < 5 or pf <= 0:
        return 0.0
    return pf * math.log(max(tc, 1)) / max(dd, 1.0)


def _row(name, r_is, r_oos, cost_label="0") -> dict:
    return {
        "name":     name,
        "cost":     cost_label,
        "is_tc":    r_is.trade_count,
        "is_pf":    round(_pf(r_is), 3),
        "is_dd":    round(float(r_is.max_drawdown_pct), 2),
        "is_cagr":  round(_cagr(r_is), 1),
        "is_tpm":   round(_tc_per_month(r_is), 1),
        "oos_tc":   r_oos.trade_count,
        "oos_pf":   round(_pf(r_oos), 3),
        "oos_dd":   round(float(r_oos.max_drawdown_pct), 2),
        "oos_cagr": round(_cagr(r_oos), 1),
        "oos_tpm":  round(_tc_per_month(r_oos), 1),
        "score":    round(_composite(r_oos), 3),   # OOS composite
        "r_is":     r_is,
        "r_oos":    r_oos,
    }


def _print_header():
    h = (f"{'Name':<32} {'IS_TC':>5} {'IS_PF':>6} {'IS_DD%':>6} {'IS_TPM':>6} {'IS_CAGR':>7}"
         f" | {'OOS_TC':>5} {'OOS_PF':>6} {'OOS_DD%':>6} {'OOS_TPM':>6} {'OOS_CAGR':>8}")
    print(h)
    print("─" * len(h))
    return len(h)


def _print_row(d):
    print(
        f"{d['name']:<32} {d['is_tc']:>5} {d['is_pf']:>6.3f} {d['is_dd']:>6.2f}"
        f" {d['is_tpm']:>6.1f} {d['is_cagr']:>7.1f}%"
        f" | {d['oos_tc']:>5} {d['oos_pf']:>6.3f} {d['oos_dd']:>6.2f}"
        f" {d['oos_tpm']:>6.1f} {d['oos_cagr']:>8.1f}%"
    )


# ── Portfolio merger ──────────────────────────────────────────────────────────

def _portfolio_row(name, results_list, initial=INITIAL_CAPITAL) -> dict:
    """Merge list of BacktestResult into combined equity curve stats."""
    from decimal import Decimal as D
    all_trades = []
    for r in results_list:
        for t in r.trades:
            all_trades.append((t.close_ts.value, float(t.raw_pnl)))
    all_trades.sort(key=lambda x: x[0])

    if not all_trades:
        return {"name": name, "is_tc": 0, "is_pf": 0.0, "is_dd": 0.0,
                "is_cagr": 0.0, "is_tpm": 0.0, "oos_tc": 0, "oos_pf": 0.0,
                "oos_dd": 0.0, "oos_cagr": 0.0, "oos_tpm": 0.0, "score": 0.0,
                "cost": "port", "r_is": None, "r_oos": None}

    init  = float(initial)
    equity = init
    peak   = equity
    max_dd = 0.0
    gp = gl = 0.0
    for _, pnl in all_trades:
        equity += pnl
        if equity > peak:
            peak = equity
        dd = (peak - equity) / init * 100.0
        if dd > max_dd:
            max_dd = dd
        if pnl > 0: gp += pnl
        else:       gl += abs(pnl)

    pf = gp / gl if gl > 0 else float("inf")
    total_pnl = sum(p for _, p in all_trades)
    first_ts  = all_trades[0][0]
    last_ts   = all_trades[-1][0]
    yrs = max((last_ts - first_ts).total_seconds() / (365.25 * 86400), 1/12)
    cagr = ((float(equity) / init) ** (1.0 / yrs) - 1.0) * 100.0 if equity > 0 else 0.0
    tpm  = len(all_trades) / (yrs * 12)

    return {
        "name":     name,
        "cost":     "port",
        "is_tc":    len(all_trades),
        "is_pf":    round(pf, 3),
        "is_dd":    round(max_dd, 2),
        "is_cagr":  round(cagr, 1),
        "is_tpm":   round(tpm, 1),
        "oos_tc":   len(all_trades),
        "oos_pf":   round(pf, 3),
        "oos_dd":   round(max_dd, 2),
        "oos_cagr": round(cagr, 1),
        "oos_tpm":  round(tpm, 1),
        "score":    round(pf * math.log(max(len(all_trades), 1)) / max(max_dd, 1.0), 3),
        "r_is":     None, "r_oos": None,
    }


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    import time

    try:
        import MetaTrader5 as mt5
    except ImportError:
        print("[ERROR] MetaTrader5 not available")
        sys.exit(1)

    if not mt5.initialize():
        print(f"[ERROR] MT5 init failed: {mt5.last_error()}")
        sys.exit(1)

    time.sleep(1)
    mt5.copy_rates_from_pos("XAUUSD", mt5.TIMEFRAME_H1, 0, 200)
    time.sleep(1)

    login    = int(os.environ.get("MT5_LOGIN",    "<MT5_ACCOUNT>"))
    password = os.environ.get("MT5_PASSWORD",     "O-AhJlH5")
    server   = os.environ.get("MT5_SERVER",       "MetaQuotes-Demo")

    if not mt5.login(login, password, server):
        print(f"[ERROR] MT5 login failed: {mt5.last_error()}")
        mt5.shutdown()
        sys.exit(1)

    acct = mt5.account_info()
    print(f"\n[MT5] {acct.login}  balance={acct.balance}  server={acct.server}")

    # ── Domain imports ──────────────────────────────────────────────────────
    from vektorix.backtest.atr_ema_adapter import ATREMAAdapter
    from vektorix.backtest.data import Mt5HistoricalFetcher
    from vektorix.backtest.regime import RegimeFilter
    from vektorix.backtest.runner import _USD
    from vektorix.backtest.strategies import (
        ChandelierExitAdapter,
        KeltnerBreakoutAdapter,
        MomentumROCAdapter,
        RSIMomentumAdapter,
    )
    from vektorix.core.risk import RiskParameters
    from vektorix.core.shared_kernel import Instrument, Money, Quantity, StrategyInstanceId, Timestamp
    from vektorix.ports.market_data import Timeframe

    fetcher     = Mt5HistoricalFetcher(mt5)
    init_bal    = Money(INITIAL_CAPITAL, _USD)

    risk_params = RiskParameters(
        total_exposure_cap=Money(Decimal("100000"), _USD),
        margin_floor=Decimal("0"),
        daily_loss_limit=Money(Decimal("2000"), _USD),
        drawdown_limit=Decimal("0.50"),
        max_position_size=Quantity(Decimal("10.0")),
    )

    sid  = StrategyInstanceId
    LOT  = Quantity(Decimal("0.01"))

    def _instr(sym): return Instrument(sym)

    # ── Phase A: Probe data availability ───────────────────────────────────
    print("\n" + "="*72)
    print("PHASE A — Data Probe")
    print("="*72)

    SYMBOLS = {
        "XAUUSD": ("XAUUSD", Decimal("100")),
        "EURUSD": ("EURUSD", Decimal("100000")),
        "GBPUSD": ("GBPUSD", Decimal("100000")),
        "GBPJPY": ("GBPJPY", Decimal("100000")),
        "NAS100": ("NAS100", Decimal("1")),
        "US30":   ("US30",   Decimal("1")),
    }
    TIMEFRAMES = [
        ("M15", Timeframe.M15),
        ("H1",  Timeframe.H1),
        ("H4",  Timeframe.H4),
    ]

    avail: dict[str, dict[str, list]] = {}
    for sym, (sym_name, cs) in SYMBOLS.items():
        avail[sym] = {}
        si = mt5.symbol_info(sym_name)
        if si is None:
            print(f"  {sym:<8} NOT in terminal")
            continue
        for tf_name, tf in TIMEFRAMES:
            bars = fetcher.fetch(_instr(sym_name), tf, Timestamp(IS_START), Timestamp(IS_END))
            n = len(bars)
            avail[sym][tf_name] = bars
            status = "OK" if n > 1000 else ("SPARSE" if n > 0 else "EMPTY")
            print(f"  {sym:<8} {tf_name:<5}  {n:>8,} bars  [{status}]")

    # Now fetch OOS bars (with warmup prefix)
    def _split_bars(sym_name, tf):
        """Return (is_bars, oos_bars_with_warmup)."""
        bars = fetcher.fetch(_instr(sym_name), tf,
                             Timestamp(IS_START), Timestamp(OOS_END))
        is_b  = [b for b in bars if IS_START  <= b.timestamp.value <= IS_END]
        oos_r = [b for b in bars if OOS_START <= b.timestamp.value <= OOS_END]
        warmup_prefix = [b for b in bars if b.timestamp.value < OOS_START][-OOS_WARMUP:]
        return is_b, warmup_prefix + oos_r

    print()

    # ── Shared bar sets ─────────────────────────────────────────────────────
    print("[DATA] Fetching all bar sets …")
    XAUUSD_H1_IS, XAUUSD_H1_OOS = _split_bars("XAUUSD", Timeframe.H1)
    print(f"  XAUUSD H1  IS={len(XAUUSD_H1_IS):,}  OOS={len(XAUUSD_H1_OOS):,}")

    # M15 for XAUUSD
    XAUUSD_M15_IS, XAUUSD_M15_OOS = _split_bars("XAUUSD", Timeframe.M15)
    print(f"  XAUUSD M15 IS={len(XAUUSD_M15_IS):,}  OOS={len(XAUUSD_M15_OOS):,}")

    # H4 for XAUUSD
    XAUUSD_H4_IS, XAUUSD_H4_OOS = _split_bars("XAUUSD", Timeframe.H4)
    print(f"  XAUUSD H4  IS={len(XAUUSD_H4_IS):,}  OOS={len(XAUUSD_H4_OOS):,}")

    # H1 for other symbols (only if available)
    other_bars = {}
    for sym in ["EURUSD", "GBPUSD", "GBPJPY", "NAS100", "US30"]:
        sym_name, cs = SYMBOLS[sym]
        si = mt5.symbol_info(sym_name)
        if si is None:
            continue
        is_b, oos_b = _split_bars(sym_name, Timeframe.H1)
        if len(is_b) > 1000:
            other_bars[sym] = (is_b, oos_b, cs)
            print(f"  {sym:<8} H1  IS={len(is_b):,}  OOS={len(oos_b):,}")

    mt5.shutdown()
    print("[MT5] Data fetch complete — terminal released.\n")

    # ── Strategy factories ──────────────────────────────────────────────────

    XAUUSD_CS = Decimal("100")
    XAUUSD_I  = _instr("XAUUSD")

    def atr_ema(instr, *, expansion=1.1, ema_f=14, ema_m=18, ema_s=24,
                stop=2.0, rr=2.0, warmup=60, atr_avg=20, sess_s=7, sess_e=16):
        return ATREMAAdapter(instr, sid(f"atr_{instr.symbol}_{expansion}_{ema_f}"),
                             lot_size=LOT, expansion_ratio=expansion,
                             ema_fast=ema_f, ema_mid=ema_m, ema_slow=ema_s,
                             atr_period=14, atr_avg_bars=atr_avg,
                             stop_atr_mult=stop, rr_ratio=rr,
                             warmup_bars=warmup,
                             session_start_utc=sess_s, session_end_utc=sess_e)

    def keltner(instr, mult=2.5, stop=2.0, rr=2.0):
        return KeltnerBreakoutAdapter(instr, sid(f"kelt_{instr.symbol}_{mult}"),
                                      lot_size=LOT, stop_atr_mult=stop, rr_ratio=rr,
                                      warmup_bars=60)

    def chandelier(instr):
        return ChandelierExitAdapter(instr, sid(f"chand_{instr.symbol}"), lot_size=LOT)

    def mom_roc(instr):
        return MomentumROCAdapter(instr, sid(f"roc_{instr.symbol}"), lot_size=LOT,
                                  fast_period=10, slow_period=50,
                                  fast_thr=0.5, slow_thr=0.2,
                                  stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60)

    def rsi_mom(instr):
        return RSIMomentumAdapter(instr, sid(f"rsi_{instr.symbol}"), lot_size=LOT)

    def adx_filtered(inner_fn, instr, threshold=20.0):
        return RegimeFilter(inner_fn(instr), adx_threshold=threshold)

    def _rb(name, strat, is_b, oos_b, instr, cs, cost=COST_REALISTIC):
        sys.stdout.write(f"  {name:<38} …\r")
        sys.stdout.flush()
        r_is  = _run(strat(),  is_b,  instr, risk_params, init_bal, cs, cost)
        r_oos = _run(strat(),  oos_b, instr, risk_params, init_bal, cs, cost)
        d = _row(name, r_is, r_oos, cost_label=f"${float(cost):.2f}")
        _print_row(d)
        return d

    # ── Run all candidates ──────────────────────────────────────────────────

    all_results = []
    _print_header()

    # ══════════════════════════════════════════════════════════════════════
    # GROUP A — XAUUSD timeframe variations
    # ══════════════════════════════════════════════════════════════════════
    print("\n── Group A: XAUUSD Timeframe Variations (ATR/EMA state machine) ──")

    # A1: Baseline H1 (BT-7 winner)
    all_results.append(_rb(
        "A1:XAUUSD_H1_ATR_EMA_1.1",
        lambda: atr_ema(XAUUSD_I, expansion=1.1, warmup=60, atr_avg=20),
        XAUUSD_H1_IS, XAUUSD_H1_OOS, XAUUSD_I, XAUUSD_CS))

    # A2: H1 tighter expansion (more signals)
    all_results.append(_rb(
        "A2:XAUUSD_H1_ATR_EMA_1.05",
        lambda: atr_ema(XAUUSD_I, expansion=1.05, warmup=60, atr_avg=20),
        XAUUSD_H1_IS, XAUUSD_H1_OOS, XAUUSD_I, XAUUSD_CS))

    # A3: H1 faster EMAs (7/10/14 — more frequent alignment)
    all_results.append(_rb(
        "A3:XAUUSD_H1_ATR_EMA_7_10_14",
        lambda: atr_ema(XAUUSD_I, expansion=1.1, ema_f=7, ema_m=10, ema_s=14, warmup=60),
        XAUUSD_H1_IS, XAUUSD_H1_OOS, XAUUSD_I, XAUUSD_CS))

    # A4: H1 very fast EMAs (5/8/13 Fibonacci)
    all_results.append(_rb(
        "A4:XAUUSD_H1_ATR_EMA_5_8_13",
        lambda: atr_ema(XAUUSD_I, expansion=1.1, ema_f=5, ema_m=8, ema_s=13, warmup=40),
        XAUUSD_H1_IS, XAUUSD_H1_OOS, XAUUSD_I, XAUUSD_CS))

    # A5: H4 (fewer but cleaner signals — frequency check)
    if len(XAUUSD_H4_IS) > 100:
        all_results.append(_rb(
            "A5:XAUUSD_H4_ATR_EMA_1.1",
            lambda: atr_ema(XAUUSD_I, expansion=1.1, warmup=60, atr_avg=20),
            XAUUSD_H4_IS, XAUUSD_H4_OOS, XAUUSD_I, XAUUSD_CS))

    # A6: M15 same parameters (noisier, but 4× more bars)
    if len(XAUUSD_M15_IS) > 1000:
        all_results.append(_rb(
            "A6:XAUUSD_M15_ATR_EMA_1.1",
            lambda: atr_ema(XAUUSD_I, expansion=1.1, warmup=240, atr_avg=80),
            XAUUSD_M15_IS, XAUUSD_M15_OOS, XAUUSD_I, XAUUSD_CS))

        # A7: M15 adapted periods (×4 for same wall-clock lookback)
        all_results.append(_rb(
            "A7:XAUUSD_M15_ATR_EMA_56_72_96",
            lambda: atr_ema(XAUUSD_I, expansion=1.1, ema_f=56, ema_m=72, ema_s=96,
                            warmup=240, atr_avg=80),
            XAUUSD_M15_IS, XAUUSD_M15_OOS, XAUUSD_I, XAUUSD_CS))

        # A8: M15 tight expansion + adapted periods
        all_results.append(_rb(
            "A8:XAUUSD_M15_ATR_EMA_tight",
            lambda: atr_ema(XAUUSD_I, expansion=1.05, ema_f=56, ema_m=72, ema_s=96,
                            warmup=240, atr_avg=80),
            XAUUSD_M15_IS, XAUUSD_M15_OOS, XAUUSD_I, XAUUSD_CS))

        # A9: M15 + wider session (5-20 UTC to catch Asia/London/NY)
        all_results.append(_rb(
            "A9:XAUUSD_M15_allday",
            lambda: atr_ema(XAUUSD_I, expansion=1.1, ema_f=56, ema_m=72, ema_s=96,
                            warmup=240, atr_avg=80, sess_s=0, sess_e=23),
            XAUUSD_M15_IS, XAUUSD_M15_OOS, XAUUSD_I, XAUUSD_CS))

    # ══════════════════════════════════════════════════════════════════════
    # GROUP B — Multi-symbol H1 (ATR/EMA)
    # ══════════════════════════════════════════════════════════════════════
    print("\n── Group B: Multi-Symbol H1 (ATR/EMA) ──")

    sym_id_counter = [0]
    sym_results = {}    # sym → (r_is, r_oos)
    for sym, (is_b, oos_b, cs) in other_bars.items():
        sym_instr = _instr(sym)
        bid = f"B{len(sym_results)+1}:{sym}_H1_ATR_EMA"
        d = _rb(bid,
                lambda i=sym_instr: atr_ema(i, expansion=1.1, warmup=60),
                is_b, oos_b, sym_instr, cs)
        all_results.append(d)
        sym_results[sym] = (d["r_is"], d["r_oos"])

    # ══════════════════════════════════════════════════════════════════════
    # GROUP C — Structural alternatives (XAUUSD H1)
    # ══════════════════════════════════════════════════════════════════════
    print("\n── Group C: Structural Alternatives (XAUUSD H1) ──")

    # C1: Keltner 2.5 (BT-7 secondary GOLD, few trades)
    all_results.append(_rb(
        "C1:XAUUSD_H1_Keltner_2.5",
        lambda: keltner(XAUUSD_I, mult=2.5),
        XAUUSD_H1_IS, XAUUSD_H1_OOS, XAUUSD_I, XAUUSD_CS))

    # C2: Chandelier Exit (654 IS trades, high freq)
    all_results.append(_rb(
        "C2:XAUUSD_H1_Chandelier",
        lambda: chandelier(XAUUSD_I),
        XAUUSD_H1_IS, XAUUSD_H1_OOS, XAUUSD_I, XAUUSD_CS))

    # C3: MomentumROC (decent OOS PF=1.5 in BT-8)
    all_results.append(_rb(
        "C3:XAUUSD_H1_MomROC",
        lambda: mom_roc(XAUUSD_I),
        XAUUSD_H1_IS, XAUUSD_H1_OOS, XAUUSD_I, XAUUSD_CS))

    # C4: RSI momentum (971 IS trades — very high freq, but PF near 1)
    all_results.append(_rb(
        "C4:XAUUSD_H1_RSI",
        lambda: rsi_mom(XAUUSD_I),
        XAUUSD_H1_IS, XAUUSD_H1_OOS, XAUUSD_I, XAUUSD_CS))

    # C5: Keltner on M15 (if available)
    if len(XAUUSD_M15_IS) > 1000:
        all_results.append(_rb(
            "C5:XAUUSD_M15_Keltner",
            lambda: KeltnerBreakoutAdapter(XAUUSD_I, sid("kelt_m15"), lot_size=LOT,
                                           stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=240),
            XAUUSD_M15_IS, XAUUSD_M15_OOS, XAUUSD_I, XAUUSD_CS))

        # C6: Chandelier on M15
        all_results.append(_rb(
            "C6:XAUUSD_M15_Chandelier",
            lambda: ChandelierExitAdapter(XAUUSD_I, sid("chand_m15"), lot_size=LOT,
                                          warmup_bars=240),
            XAUUSD_M15_IS, XAUUSD_M15_OOS, XAUUSD_I, XAUUSD_CS))

    # ══════════════════════════════════════════════════════════════════════
    # GROUP D — Regime-filtered (XAUUSD H1)
    # ══════════════════════════════════════════════════════════════════════
    print("\n── Group D: Regime-Filtered (ADX) ──")

    # D1: ATR/EMA + ADX>20 (permissive filter — more trades than ADX>25/30)
    all_results.append(_rb(
        "D1:XAUUSD_H1_ATR_EMA_ADX20",
        lambda: adx_filtered(lambda i: atr_ema(i, expansion=1.1, warmup=60), XAUUSD_I, 20.0),
        XAUUSD_H1_IS, XAUUSD_H1_OOS, XAUUSD_I, XAUUSD_CS))

    # D2: Keltner + ADX>20
    all_results.append(_rb(
        "D2:XAUUSD_H1_Keltner_ADX20",
        lambda: adx_filtered(lambda i: keltner(i, mult=2.5), XAUUSD_I, 20.0),
        XAUUSD_H1_IS, XAUUSD_H1_OOS, XAUUSD_I, XAUUSD_CS))

    # ══════════════════════════════════════════════════════════════════════
    # GROUP E — Portfolio combinations (H1, costs included)
    # ══════════════════════════════════════════════════════════════════════
    print("\n── Group E: Portfolio Combinations (H1, costs applied per-strategy) ──")

    # E1: 3-strategy XAUUSD portfolio (ATR/EMA + Keltner + MomROC)
    e1_is_results  = []
    e1_oos_results = []
    for fn, nm in [(lambda: atr_ema(XAUUSD_I, expansion=1.1), "atr_ema"),
                   (lambda: keltner(XAUUSD_I, mult=2.5), "kelt"),
                   (lambda: mom_roc(XAUUSD_I), "roc")]:
        ri = _run(fn(), XAUUSD_H1_IS,  XAUUSD_I, risk_params, init_bal, XAUUSD_CS, COST_REALISTIC)
        ro = _run(fn(), XAUUSD_H1_OOS, XAUUSD_I, risk_params, init_bal, XAUUSD_CS, COST_REALISTIC)
        e1_is_results.append(ri)
        e1_oos_results.append(ro)
    d = _portfolio_row("E1:XAUUSD_3strat_ATR+Kelt+ROC_IS", e1_is_results)
    d_oos = _portfolio_row("E1:XAUUSD_3strat_ATR+Kelt+ROC_OOS", e1_oos_results)
    combined_E1 = {
        "name": "E1:XAUUSD_3strat_ATR+Kelt+ROC", "cost": "$1.40",
        "is_tc": d["is_tc"], "is_pf": d["is_pf"], "is_dd": d["is_dd"],
        "is_cagr": d["is_cagr"], "is_tpm": d["is_tpm"],
        "oos_tc": d_oos["oos_tc"], "oos_pf": d_oos["oos_pf"], "oos_dd": d_oos["oos_dd"],
        "oos_cagr": d_oos["oos_cagr"], "oos_tpm": d_oos["oos_tpm"],
        "score": d_oos["score"], "r_is": None, "r_oos": None,
    }
    all_results.append(combined_E1)
    _print_row(combined_E1)

    # E2: Multi-symbol portfolio (XAUUSD + top FX H1)
    if len(other_bars) >= 2:
        e2_is  = [e["r_is"]  for e in all_results if e["name"].startswith("B") and e["r_is"] is not None]
        e2_oos = [e["r_oos"] for e in all_results if e["name"].startswith("B") and e["r_oos"] is not None]
        # Add XAUUSD baseline
        xau_is  = _run(atr_ema(XAUUSD_I, expansion=1.1), XAUUSD_H1_IS,
                       XAUUSD_I, risk_params, init_bal, XAUUSD_CS, COST_REALISTIC)
        xau_oos = _run(atr_ema(XAUUSD_I, expansion=1.1), XAUUSD_H1_OOS,
                       XAUUSD_I, risk_params, init_bal, XAUUSD_CS, COST_REALISTIC)
        e2_is  = [xau_is]  + e2_is
        e2_oos = [xau_oos] + e2_oos
        d = _portfolio_row("E2:MULTI_SYM_PORTFOLIO_IS", e2_is)
        d_oos = _portfolio_row("E2:MULTI_SYM_PORTFOLIO_OOS", e2_oos)
        combined_E2 = {
            "name": "E2:MultiSym_XAU+FX_Portfolio", "cost": "$1.40",
            "is_tc": d["is_tc"], "is_pf": d["is_pf"], "is_dd": d["is_dd"],
            "is_cagr": d["is_cagr"], "is_tpm": d["is_tpm"],
            "oos_tc": d_oos["oos_tc"], "oos_pf": d_oos["oos_pf"], "oos_dd": d_oos["oos_dd"],
            "oos_cagr": d_oos["oos_cagr"], "oos_tpm": d_oos["oos_tpm"],
            "score": d_oos["score"], "r_is": None, "r_oos": None,
        }
        all_results.append(combined_E2)
        _print_row(combined_E2)

    # E3: XAUUSD 5-strategy portfolio (diversity)
    e3_fns = [
        lambda: atr_ema(XAUUSD_I, expansion=1.1),
        lambda: keltner(XAUUSD_I, mult=2.5),
        lambda: mom_roc(XAUUSD_I),
        lambda: chandelier(XAUUSD_I),
        lambda: atr_ema(XAUUSD_I, expansion=1.05, ema_f=7, ema_m=10, ema_s=14),
    ]
    e3_is_r = [_run(f(), XAUUSD_H1_IS,  XAUUSD_I, risk_params, init_bal, XAUUSD_CS, COST_REALISTIC) for f in e3_fns]
    e3_oos_r = [_run(f(), XAUUSD_H1_OOS, XAUUSD_I, risk_params, init_bal, XAUUSD_CS, COST_REALISTIC) for f in e3_fns]
    d3 = _portfolio_row("E3_IS", e3_is_r)
    d3o = _portfolio_row("E3_OOS", e3_oos_r)
    combined_E3 = {
        "name": "E3:XAUUSD_5strat_portfolio", "cost": "$1.40",
        "is_tc": d3["is_tc"], "is_pf": d3["is_pf"], "is_dd": d3["is_dd"],
        "is_cagr": d3["is_cagr"], "is_tpm": d3["is_tpm"],
        "oos_tc": d3o["oos_tc"], "oos_pf": d3o["oos_pf"], "oos_dd": d3o["oos_dd"],
        "oos_cagr": d3o["oos_cagr"], "oos_tpm": d3o["oos_tpm"],
        "score": d3o["score"], "r_is": None, "r_oos": None,
    }
    all_results.append(combined_E3)
    _print_row(combined_E3)

    # ══════════════════════════════════════════════════════════════════════
    # Final Ranking
    # ══════════════════════════════════════════════════════════════════════
    print("\n\n" + "="*72)
    print("FINAL RANKING — All candidates ranked by OOS composite score")
    print("(composite = OOS_PF × ln(OOS_TC) / max(OOS_DD%,1))")
    print("="*72)

    # Filter out zero-trade results
    valid = [d for d in all_results if d["oos_tc"] >= 5]
    ranked = sorted(valid, key=lambda d: d["score"], reverse=True)

    print(f"\n{'Rk':<3} {'Name':<38} {'OOS_TPM':>7} {'OOS_PF':>7} {'OOS_DD%':>7} "
          f"{'OOS_CAGR':>9} {'Score':>7} {'Verdict'}")
    print("─" * 90)

    for rank, d in enumerate(ranked, 1):
        tpm  = d["oos_tpm"]
        pf   = d["oos_pf"]
        dd   = d["oos_dd"]
        cagr = d["oos_cagr"]
        sc   = d["score"]

        freq_ok = tpm  >= TARGET_TC_MONTH
        pf_ok   = pf   >= TARGET_PF
        dd_ok   = dd   <= TARGET_DD

        if freq_ok and pf_ok and dd_ok:
            verdict = "★ GOLD"
        elif pf_ok and dd_ok:
            verdict = "✓ GREEN (low freq)"
        elif freq_ok and dd_ok:
            verdict = "~ FREQ (low PF)"
        elif pf > 1.0 and dd_ok:
            verdict = "· WEAK"
        else:
            verdict = "✗ FAIL"

        print(f"{rank:<3} {d['name']:<38} {tpm:>7.1f} {pf:>7.3f} {dd:>7.2f}"
              f" {cagr:>9.1f}% {sc:>7.3f}  {verdict}")

    # ── Key findings ────────────────────────────────────────────────────────
    print("\n" + "="*72)
    print("KEY FINDINGS")
    print("="*72)

    gold = [d for d in ranked if d["oos_tpm"] >= TARGET_TC_MONTH
                               and d["oos_pf"] >= TARGET_PF
                               and d["oos_dd"] <= TARGET_DD]

    green_no_freq = [d for d in ranked if d["oos_pf"] >= TARGET_PF
                                        and d["oos_dd"] <= TARGET_DD
                                        and d["oos_tpm"] < TARGET_TC_MONTH]

    freq_candidates = [d for d in ranked if d["oos_tpm"] >= TARGET_TC_MONTH]

    if gold:
        print(f"\n★ GOLD candidates meeting ALL targets (TC≥{TARGET_TC_MONTH}/mo, "
              f"PF≥{TARGET_PF}, DD<{TARGET_DD}%):")
        for d in gold:
            print(f"   {d['name']}")
            print(f"     TPM={d['oos_tpm']:.1f}  PF={d['oos_pf']:.3f}  "
                  f"DD={d['oos_dd']:.1f}%  CAGR={d['oos_cagr']:.1f}%")
    else:
        print(f"\n★ NO candidate meets ALL targets simultaneously.")

    if green_no_freq:
        print(f"\n✓ GREEN candidates (PF≥{TARGET_PF}, DD<{TARGET_DD}% but "
              f"<{TARGET_TC_MONTH} trades/mo):")
        for d in green_no_freq[:5]:
            print(f"   {d['name']:38} TPM={d['oos_tpm']:.1f}  PF={d['oos_pf']:.3f}  "
                  f"DD={d['oos_dd']:.1f}%  CAGR={d['oos_cagr']:.1f}%")

    print(f"\n~ Highest frequency candidates (>={TARGET_TC_MONTH} trades/mo):")
    for d in sorted(freq_candidates, key=lambda x: x["oos_tpm"], reverse=True)[:5]:
        print(f"   {d['name']:38} TPM={d['oos_tpm']:.1f}  PF={d['oos_pf']:.3f}  "
              f"DD={d['oos_dd']:.1f}%  CAGR={d['oos_cagr']:.1f}%")

    # ── Final recommendation ─────────────────────────────────────────────────
    print("\n" + "="*72)
    print("ANSWER: Fastest statistically defensible path $5,000 → $6,000")
    print("="*72)

    if ranked:
        best = ranked[0]
        print(f"\nBest overall (OOS composite): {best['name']}")
        print(f"  OOS Trades/month:  {best['oos_tpm']:.1f}")
        print(f"  OOS Profit Factor: {best['oos_pf']:.3f}")
        print(f"  OOS Max Drawdown:  {best['oos_dd']:.1f}%")
        print(f"  OOS CAGR:          {best['oos_cagr']:.1f}%")

        ann_pnl = best['oos_cagr'] / 100 * float(INITIAL_CAPITAL) if best['oos_cagr'] > 0 else 0
        needed  = float(GOAL - INITIAL_CAPITAL)
        eta_mo  = (needed / ann_pnl * 12) if ann_pnl > 0 else float("inf")
        print(f"  Annual PnL:        ~${ann_pnl:.0f}")
        print(f"  ETA to +$1,000:    {'never' if ann_pnl <= 0 else f'{eta_mo:.0f} months'}")

        if gold:
            best_g = gold[0]
            print(f"\nFastest GOLD candidate: {best_g['name']}")
            print(f"  OOS CAGR: {best_g['oos_cagr']:.1f}%  →  ~${best_g['oos_cagr']/100*5000:.0f}/year")
        elif green_no_freq:
            best_g = green_no_freq[0]
            print(f"\nNo GOLD found. Best GREEN: {best_g['name']}")
            print(f"  Missing: frequency ({best_g['oos_tpm']:.1f} trades/mo vs {TARGET_TC_MONTH} target)")
            print(f"  Recommendation: PORTFOLIO of multiple GREEN strategies")
            # Calculate portfolio combo needed
            strategies_to_combine = math.ceil(TARGET_TC_MONTH / max(best_g["oos_tpm"], 0.1))
            print(f"  Need ~{strategies_to_combine} uncorrelated strategies to hit {TARGET_TC_MONTH} trades/month target")
        else:
            print("\nNo candidate meets PF≥1.3 + DD<15% after costs.")
            print("Structural edge is insufficient at H1 frequency with $1.40/trade cost.")

    print("\n" + "="*72)
    print("[BT-9] Complete.")


if __name__ == "__main__":
    main()
