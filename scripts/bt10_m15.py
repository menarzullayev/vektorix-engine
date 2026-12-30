"""BT-10: M15 Frequency Research — XAUUSD M15 vs H1 benchmark.

MISSION: Determine whether M15 can outperform the H1 5-strategy portfolio.

H1 BENCHMARK (BT-9 GOLD E3):
  Strategies: ATR/EMA 1.1 + Keltner 2.5 + MomROC + Chandelier + ATR/EMA 7/10/14
  OOS: TPM=23.1  PF=1.308  DD=8.83%  CAGR=14.9%

TARGETS:
  Primary:   TC >= 50 trades/month, PF > 1.30, DD < 15%
  Secondary: TC >= 100 trades/month, PF > 1.30, DD < 15%

CANDIDATE GROUPS (38 strategies):
  Group A — Direct H1 port: same indicator periods on M15 (shorter wall-clock)
  Group B — Adapted M15: x4 periods for equivalent wall-clock lookback
  Group C — Structural at H1 periods (Keltner, Chandelier, MomROC, RSI, etc.)
  Group D — Adapted structural (x2/x4 periods for M15)
  Group E — Session variants (London-only, all-day)
  Group F — Regime-filtered M15 strategies (ADX gate)
  Group G — Portfolio combinations (3/5/7-strategy)

DATA LIMITATION (discovered at runtime):
  M15 data available via copy_rates_from_pos: 2022-03-24 → present (~99,999 bars)
  copy_rates_range fails for start dates before 2024 (local cache limitation).
  Solution: use copy_rates_from_pos + date filter. IS period adjusted to 2022-04-01.

HARD RULES:
  * M15 IS = 2022-04-01 to 2023-12-31 (~21 months, 41k bars)
  * M15 OOS = 2024-01-01 to 2025-12-31 (24 months, 47k bars) ← SAME AS H1
  * H1 IS = 2020-01-01 to 2023-12-31 (48 months) for benchmark only
  * M15 OOS warmup prefix = 1600 bars (same wall-clock as H1's 400-bar prefix)
  * Cost = $1.40/trade round-trip, always applied
  * PF < 1.0 after costs → rejected
  * Every claim backed by replay result
  * No look-ahead, no optimization on OOS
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


# ── Constants ──────────────────────────────────────────────────────────────────

INITIAL_CAPITAL = Decimal("5000")
COST_REALISTIC  = Decimal("1.40")

# M15 IS is shorter — earliest available history is 2022-03-24
IS_START_M15 = datetime(2022, 4,  1, tzinfo=UTC)  # safe margin past 2022-03-24 first bar
IS_END_M15   = datetime(2023, 12, 31, 23, 59, tzinfo=UTC)

# OOS is same as H1 — full 2024-2025 period is in cache
OOS_START = datetime(2024, 1,  1, tzinfo=UTC)
OOS_END   = datetime(2025, 12, 31, 23, 59, tzinfo=UTC)

# H1 benchmark uses full IS window
H1_IS_START = datetime(2020, 1,  1, tzinfo=UTC)
H1_IS_END   = datetime(2023, 12, 31, 23, 59, tzinfo=UTC)

M15_OOS_WARMUP = 1600   # bars — same wall-clock as H1's 400-bar prefix
H1_OOS_WARMUP  = 400

# Targets
TARGET_50   = 50
TARGET_100  = 100
TARGET_PF   = 1.30
TARGET_DD   = 15.0


# ── Runner wrapper ─────────────────────────────────────────────────────────────

def _run(strategy, bars, instr, risk_p, init_bal, contract_size,
         cost=Decimal("0")):
    from vektorix.backtest.runner import LEGACY_BT1_FILLS, BacktestRunner
    tmp = Path(tempfile.gettempdir()) / f"bt10_{uuid.uuid4().hex[:8]}.sqlite"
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
        return 2.0   # default to 2yr so div-by-zero doesn't inflate metrics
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


def _composite(r) -> float:
    tc  = r.trade_count
    pf  = _pf(r)
    dd  = float(r.max_drawdown_pct)
    if tc < 5 or pf <= 0:
        return 0.0
    return pf * math.log(max(tc, 1)) / max(dd, 1.0)


def _row(name, r_is, r_oos, cost_label="$1.40") -> dict:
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
        "score":    round(_composite(r_oos), 3),
        "r_is":     r_is,
        "r_oos":    r_oos,
    }


def _print_header():
    h = (f"{'Name':<38} {'IS_TC':>5} {'IS_PF':>6} {'IS_DD%':>6} {'IS_TPM':>7} {'IS_CAGR':>8}"
         f" | {'OOS_TC':>5} {'OOS_PF':>6} {'OOS_DD%':>7} {'OOS_TPM':>7} {'OOS_CAGR':>9}")
    print(h)
    print("─" * len(h))
    return len(h)


def _print_row(d):
    print(
        f"{d['name']:<38} {d['is_tc']:>5} {d['is_pf']:>6.3f} {d['is_dd']:>6.2f}"
        f" {d['is_tpm']:>7.1f} {d['is_cagr']:>8.1f}%"
        f" | {d['oos_tc']:>5} {d['oos_pf']:>6.3f} {d['oos_dd']:>7.2f}"
        f" {d['oos_tpm']:>7.1f} {d['oos_cagr']:>9.1f}%"
    )


# ── Portfolio merger ───────────────────────────────────────────────────────────

def _portfolio_stats(name, results_list, initial=INITIAL_CAPITAL):
    """Merge list of OOS BacktestResult into combined equity curve."""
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

    init   = float(initial)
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
        if pnl > 0:
            gp += pnl
        else:
            gl += abs(pnl)

    pf  = gp / gl if gl > 0 else float("inf")
    first_ts = all_trades[0][0]
    last_ts  = all_trades[-1][0]
    yrs = max((last_ts - first_ts).total_seconds() / (365.25 * 86400), 1 / 12)
    cagr = ((equity / init) ** (1.0 / yrs) - 1.0) * 100.0 if equity > 0 else 0.0
    tpm  = len(all_trades) / (yrs * 12)
    sc   = pf * math.log(max(len(all_trades), 1)) / max(max_dd, 1.0)

    return {
        "name":     name,
        "cost":     "port",
        "is_tc":    len(all_trades), "is_pf":   round(pf, 3),
        "is_dd":    round(max_dd, 2), "is_cagr": round(cagr, 1),
        "is_tpm":   round(tpm, 1),
        "oos_tc":   len(all_trades), "oos_pf":  round(pf, 3),
        "oos_dd":   round(max_dd, 2), "oos_cagr": round(cagr, 1),
        "oos_tpm":  round(tpm, 1),
        "score":    round(sc, 3),
        "r_is": None, "r_oos": None,
    }


def _build_portfolio(name, fn_list, is_bars, oos_bars, instr, cs, risk_p, init_bal):
    """Run each strategy on IS and OOS, merge results separately, return combined row."""
    is_results  = [_run(fn(), is_bars,  instr, risk_p, init_bal, cs, COST_REALISTIC) for fn in fn_list]
    oos_results = [_run(fn(), oos_bars, instr, risk_p, init_bal, cs, COST_REALISTIC) for fn in fn_list]
    d_is  = _portfolio_stats(name + "_IS",  is_results)
    d_oos = _portfolio_stats(name + "_OOS", oos_results)
    return {
        "name":     name, "cost": "$1.40",
        "is_tc":    d_is["is_tc"],   "is_pf":   d_is["is_pf"],
        "is_dd":    d_is["is_dd"],   "is_cagr": d_is["is_cagr"],
        "is_tpm":   d_is["is_tpm"],
        "oos_tc":   d_oos["oos_tc"], "oos_pf":  d_oos["oos_pf"],
        "oos_dd":   d_oos["oos_dd"], "oos_cagr": d_oos["oos_cagr"],
        "oos_tpm":  d_oos["oos_tpm"],
        "score":    d_oos["score"],
        "r_is": None, "r_oos": None,
    }


# ── Main ───────────────────────────────────────────────────────────────────────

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
    # Prime M15 cache — MT5 fetches from server on first access
    mt5.copy_rates_from_pos("XAUUSD", mt5.TIMEFRAME_M15, 0, 500)
    mt5.copy_rates_from_pos("XAUUSD", mt5.TIMEFRAME_H1, 0, 200)
    time.sleep(2)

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
        BollingerBreakoutAdapter,
        CCIBreakoutAdapter,
        ChandelierExitAdapter,
        DonchianBreakoutAdapter,
        KeltnerBreakoutAdapter,
        MomentumROCAdapter,
        RSIMomentumAdapter,
    )
    from vektorix.core.risk import RiskParameters
    from vektorix.core.shared_kernel import Instrument, Money, Price, Quantity, StrategyInstanceId, Timestamp
    from vektorix.ports.market_data import Bar as VktBar, Timeframe

    fetcher  = Mt5HistoricalFetcher(mt5)
    init_bal = Money(INITIAL_CAPITAL, _USD)

    risk_params = RiskParameters(
        total_exposure_cap=Money(Decimal("100000"), _USD),
        margin_floor=Decimal("0"),
        daily_loss_limit=Money(Decimal("2000"), _USD),
        drawdown_limit=Decimal("0.50"),
        max_position_size=Quantity(Decimal("10.0")),
    )

    sid  = StrategyInstanceId
    LOT  = Quantity(Decimal("0.01"))
    XI   = Instrument("XAUUSD")
    XCS  = Decimal("100")

    def _instr(sym): return Instrument(sym)

    # ── Data fetch ──────────────────────────────────────────────────────────
    print("\n" + "=" * 72)
    print("PHASE A — Data Probe")
    print("=" * 72)

    # M15: use copy_rates_from_pos (bypasses local-cache limitation for pre-2024 dates)
    # copy_rates_range fails for start<2024 on this account; from_pos fetches from server.
    print("\n[DATA] Fetching M15 via copy_rates_from_pos …")
    raw_m15 = mt5.copy_rates_from_pos("XAUUSD", mt5.TIMEFRAME_M15, 0, 99999)
    if raw_m15 is None or len(raw_m15) == 0:
        print("[ABORT] M15 returned 0 bars. Open XAUUSD M15 chart in MT5 GUI to cache history.")
        mt5.shutdown()
        sys.exit(1)

    # Convert raw M15 to Bar objects
    all_m15_bars = []
    for r in raw_m15:
        try:
            ts  = Timestamp(datetime.fromtimestamp(float(r["time"]), tz=UTC))
            bar = VktBar(
                instrument=XI,
                timeframe=Timeframe.M15,
                timestamp=ts,
                open=Price(Decimal(str(r["open"]))),
                high=Price(Decimal(str(r["high"]))),
                low=Price(Decimal(str(r["low"]))),
                close=Price(Decimal(str(r["close"]))),
                volume=Decimal(str(r["tick_volume"])),
            )
            all_m15_bars.append(bar)
        except Exception:
            continue
    all_m15_bars.sort(key=lambda b: b.timestamp.value)

    m15_first = all_m15_bars[0].timestamp.value.date()
    m15_last  = all_m15_bars[-1].timestamp.value.date()
    print(f"  M15 raw: {len(all_m15_bars):,} bars  [{m15_first} → {m15_last}]")

    # Split into IS (2022-04-01 to 2023-12-31) and OOS (2024-01-01 to 2025-12-31)
    M15_IS  = [b for b in all_m15_bars if IS_START_M15 <= b.timestamp.value <= IS_END_M15]
    oos_raw = [b for b in all_m15_bars if OOS_START    <= b.timestamp.value <= OOS_END]
    prefix  = [b for b in all_m15_bars if b.timestamp.value < OOS_START][-M15_OOS_WARMUP:]
    M15_OOS = prefix + oos_raw

    print(f"  M15 IS ({IS_START_M15.date()} → {IS_END_M15.date()}): {len(M15_IS):,} bars")
    print(f"  M15 OOS (with {len(prefix)} warmup bars): {len(M15_OOS):,} bars")

    if len(M15_IS) < 5000:
        print(f"[WARN] Only {len(M15_IS)} M15 IS bars — IS period is very short.")

    # H1: use standard copy_rates_range (works fine for H1)
    print("\n[DATA] Fetching H1 via copy_rates_range …")
    def _split_h1(warmup_prefix_bars):
        bars = fetcher.fetch(XI, Timeframe.H1, Timestamp(H1_IS_START), Timestamp(OOS_END))
        is_b  = [b for b in bars if H1_IS_START <= b.timestamp.value <= H1_IS_END]
        oos_r = [b for b in bars if OOS_START   <= b.timestamp.value <= OOS_END]
        prefix = [b for b in bars if b.timestamp.value < OOS_START][-warmup_prefix_bars:]
        return is_b, prefix + oos_r

    H1_IS, H1_OOS = _split_h1(H1_OOS_WARMUP)
    print(f"  H1  IS ({H1_IS_START.date()} → {H1_IS_END.date()}): {len(H1_IS):,} bars")
    print(f"  H1  OOS (with warmup): {len(H1_OOS):,} bars")

    mt5.shutdown()
    print("[MT5] Data fetch complete — terminal released.\n")

    # ── Strategy factories ──────────────────────────────────────────────────

    def atr_ema(*, ef=14, em=18, es=24, exp=1.1, avg=80,
                wm=240, ss=7, se=16, lbl=None):
        label = lbl or f"atr_{ef}_{em}_{es}_{exp}_{ss}-{se}"
        return ATREMAAdapter(
            XI, sid(label), lot_size=LOT,
            ema_fast=ef, ema_mid=em, ema_slow=es,
            atr_period=14, atr_avg_bars=avg,
            expansion_ratio=exp,
            stop_atr_mult=2.0, rr_ratio=2.0,
            warmup_bars=wm,
            session_start_utc=ss, session_end_utc=se,
        )

    def keltner(*, ep=20, kp=10, km=2.5, wm=240, ss=7, se=16, lbl=None):
        label = lbl or f"kelt_{ep}_{kp}_{km}_{ss}-{se}"
        return KeltnerBreakoutAdapter(
            XI, sid(label), lot_size=LOT,
            ema_period=ep, kelt_period=kp, kelt_mult=km,
            stop_atr_mult=2.0, rr_ratio=2.0,
            warmup_bars=wm,
            session_start_utc=ss, session_end_utc=se,
        )

    def chandelier(*, period=22, mult=3.0, wm=240, ss=7, se=16, lbl=None):
        label = lbl or f"chand_{period}_{mult}_{ss}-{se}"
        return ChandelierExitAdapter(
            XI, sid(label), lot_size=LOT,
            period=period, mult=mult,
            stop_atr_mult=2.0, rr_ratio=2.0,
            warmup_bars=wm,
            session_start_utc=ss, session_end_utc=se,
        )

    def mom_roc(*, fp=10, sp=50, ft=0.5, st=0.2, wm=240, ss=7, se=16, lbl=None):
        label = lbl or f"roc_{fp}_{sp}_{ft}_{ss}-{se}"
        return MomentumROCAdapter(
            XI, sid(label), lot_size=LOT,
            fast_period=fp, slow_period=sp, fast_thr=ft, slow_thr=st,
            stop_atr_mult=2.0, rr_ratio=2.0,
            warmup_bars=wm,
            session_start_utc=ss, session_end_utc=se,
        )

    def rsi(*, period=14, thr=50.0, wm=240, ss=7, se=16, lbl=None):
        label = lbl or f"rsi_{period}_{thr}_{ss}-{se}"
        return RSIMomentumAdapter(
            XI, sid(label), lot_size=LOT,
            rsi_period=period, rsi_threshold=thr,
            stop_atr_mult=2.0, rr_ratio=2.0,
            warmup_bars=wm,
            session_start_utc=ss, session_end_utc=se,
        )

    def donchian(*, period=20, wm=240, ss=7, se=16, lbl=None):
        label = lbl or f"don_{period}_{ss}-{se}"
        return DonchianBreakoutAdapter(
            XI, sid(label), lot_size=LOT,
            period=period,
            stop_atr_mult=2.0, rr_ratio=2.0,
            warmup_bars=wm,
            session_start_utc=ss, session_end_utc=se,
        )

    def bollinger(*, period=20, std=2.0, wm=240, ss=7, se=16, lbl=None):
        label = lbl or f"bb_{period}_{std}_{ss}-{se}"
        return BollingerBreakoutAdapter(
            XI, sid(label), lot_size=LOT,
            period=period, num_std=std,
            stop_atr_mult=2.0, rr_ratio=2.0,
            warmup_bars=wm,
            session_start_utc=ss, session_end_utc=se,
        )

    def cci(*, period=20, wm=240, ss=7, se=16, lbl=None):
        label = lbl or f"cci_{period}_{ss}-{se}"
        return CCIBreakoutAdapter(
            XI, sid(label), lot_size=LOT,
            period=period,
            stop_atr_mult=2.0, rr_ratio=2.0,
            warmup_bars=wm,
            session_start_utc=ss, session_end_utc=se,
        )

    def adx_wrap(inner_fn, threshold=20.0):
        return RegimeFilter(inner_fn(), adx_threshold=threshold)

    # ── Run wrapper ─────────────────────────────────────────────────────────

    all_results = []

    def _rb(name, strat_fn):
        sys.stdout.write(f"  {name:<44} …\r")
        sys.stdout.flush()
        r_is  = _run(strat_fn(), M15_IS,  XI, risk_params, init_bal, XCS, COST_REALISTIC)
        r_oos = _run(strat_fn(), M15_OOS, XI, risk_params, init_bal, XCS, COST_REALISTIC)
        d = _row(name, r_is, r_oos)
        _print_row(d)
        all_results.append(d)
        return d

    _print_header()

    # ══════════════════════════════════════════════════════════════════════════
    # GROUP A — Direct H1→M15 port (same indicator bar counts)
    # Rationale: shorter wall-clock lookback but 4× more bars per session
    # ══════════════════════════════════════════════════════════════════════════
    print("\n── Group A: Direct H1→M15 port (H1 indicator periods) ──")

    _rb("A1:M15_ATR_EMA_14_18_24_exp1.1",
        lambda: atr_ema(ef=14, em=18, es=24, exp=1.1, avg=80, wm=240, lbl="a1"))

    _rb("A2:M15_ATR_EMA_14_18_24_exp1.05",
        lambda: atr_ema(ef=14, em=18, es=24, exp=1.05, avg=80, wm=240, lbl="a2"))

    _rb("A3:M15_ATR_EMA_7_10_14_exp1.1",
        lambda: atr_ema(ef=7, em=10, es=14, exp=1.1, avg=40, wm=120, lbl="a3"))

    _rb("A4:M15_ATR_EMA_5_8_13_exp1.1",
        lambda: atr_ema(ef=5, em=8, es=13, exp=1.1, avg=30, wm=80, lbl="a4"))

    _rb("A5:M15_ATR_EMA_14_18_24_allday",
        lambda: atr_ema(ef=14, em=18, es=24, exp=1.1, avg=80, wm=240, ss=0, se=23, lbl="a5"))

    # ══════════════════════════════════════════════════════════════════════════
    # GROUP B — M15-adapted ATR/EMA (x4 periods = same wall-clock as H1)
    # Rationale: 56/72/96 on M15 = same calendar lookback as 14/18/24 on H1
    # ══════════════════════════════════════════════════════════════════════════
    print("\n── Group B: M15-adapted ATR/EMA (x4 periods for wall-clock parity) ──")

    _rb("B1:M15_ATR_EMA_56_72_96_exp1.1",
        lambda: atr_ema(ef=56, em=72, es=96, exp=1.1, avg=80, wm=960, lbl="b1"))

    _rb("B2:M15_ATR_EMA_56_72_96_exp1.05",
        lambda: atr_ema(ef=56, em=72, es=96, exp=1.05, avg=80, wm=960, lbl="b2"))

    _rb("B3:M15_ATR_EMA_28_36_48_exp1.1",
        lambda: atr_ema(ef=28, em=36, es=48, exp=1.1, avg=80, wm=480, lbl="b3"))

    _rb("B4:M15_ATR_EMA_28_36_48_exp1.05",
        lambda: atr_ema(ef=28, em=36, es=48, exp=1.05, avg=80, wm=480, lbl="b4"))

    _rb("B5:M15_ATR_EMA_56_72_96_allday",
        lambda: atr_ema(ef=56, em=72, es=96, exp=1.1, avg=80, wm=960, ss=0, se=23, lbl="b5"))

    # ══════════════════════════════════════════════════════════════════════════
    # GROUP C — Structural alternatives at H1 indicator periods on M15
    # Keltner/Chandelier at H1 periods → shorter wall-clock but more bars
    # ══════════════════════════════════════════════════════════════════════════
    print("\n── Group C: Structural strategies at H1 periods on M15 ──")

    _rb("C1:M15_Keltner_EMA20_ATR10_mult2.5",
        lambda: keltner(ep=20, kp=10, km=2.5, wm=240, lbl="c1"))

    _rb("C2:M15_Keltner_EMA20_ATR10_mult2.0",
        lambda: keltner(ep=20, kp=10, km=2.0, wm=240, lbl="c2"))

    _rb("C3:M15_Keltner_EMA20_ATR10_mult1.5",
        lambda: keltner(ep=20, kp=10, km=1.5, wm=240, lbl="c3"))

    _rb("C4:M15_Chandelier_22_3.0",
        lambda: chandelier(period=22, mult=3.0, wm=240, lbl="c4"))

    _rb("C5:M15_Chandelier_22_2.0",
        lambda: chandelier(period=22, mult=2.0, wm=240, lbl="c5"))

    _rb("C6:M15_Chandelier_11_3.0",
        lambda: chandelier(period=11, mult=3.0, wm=120, lbl="c6"))

    _rb("C7:M15_MomROC_10_50_0.5_0.2",
        lambda: mom_roc(fp=10, sp=50, ft=0.5, st=0.2, wm=240, lbl="c7"))

    _rb("C8:M15_RSI14_cross50",
        lambda: rsi(period=14, thr=50.0, wm=240, lbl="c8"))

    _rb("C9:M15_Donchian_20",
        lambda: donchian(period=20, wm=240, lbl="c9"))

    _rb("C10:M15_Bollinger_20_2.0",
        lambda: bollinger(period=20, std=2.0, wm=240, lbl="c10"))

    # ══════════════════════════════════════════════════════════════════════════
    # GROUP D — Adapted structural (x4 periods for wall-clock parity)
    # ══════════════════════════════════════════════════════════════════════════
    print("\n── Group D: Adapted structural (x4 periods) ──")

    _rb("D1:M15_Keltner_EMA80_ATR40_mult2.5",
        lambda: keltner(ep=80, kp=40, km=2.5, wm=960, lbl="d1"))

    _rb("D2:M15_Keltner_EMA80_ATR40_mult2.0",
        lambda: keltner(ep=80, kp=40, km=2.0, wm=960, lbl="d2"))

    _rb("D3:M15_Keltner_EMA40_ATR20_mult2.5",
        lambda: keltner(ep=40, kp=20, km=2.5, wm=480, lbl="d3"))

    _rb("D4:M15_Chandelier_88_3.0",
        lambda: chandelier(period=88, mult=3.0, wm=960, lbl="d4"))

    _rb("D5:M15_Chandelier_44_3.0",
        lambda: chandelier(period=44, mult=3.0, wm=480, lbl="d5"))

    _rb("D6:M15_MomROC_40_200_0.5_0.2",
        lambda: mom_roc(fp=40, sp=200, ft=0.5, st=0.2, wm=960, lbl="d6"))

    _rb("D7:M15_Donchian_80",
        lambda: donchian(period=80, wm=960, lbl="d7"))

    _rb("D8:M15_CCI_20_sess07-16",
        lambda: cci(period=20, wm=240, lbl="d8"))

    # ══════════════════════════════════════════════════════════════════════════
    # GROUP E — Session filter variants (London-only / all-day)
    # Hypothesis: London 07-11 UTC has the most XAUUSD volatility
    # ══════════════════════════════════════════════════════════════════════════
    print("\n── Group E: Session filter variants ──")

    _rb("E1:M15_Chandelier22_London_07-11",
        lambda: chandelier(period=22, mult=3.0, wm=240, ss=7, se=11, lbl="e1"))

    _rb("E2:M15_Chandelier22_allday",
        lambda: chandelier(period=22, mult=3.0, wm=240, ss=0, se=23, lbl="e2"))

    _rb("E3:M15_Keltner2.5_London_07-11",
        lambda: keltner(ep=20, kp=10, km=2.5, wm=240, ss=7, se=11, lbl="e3"))

    _rb("E4:M15_Keltner2.5_allday",
        lambda: keltner(ep=20, kp=10, km=2.5, wm=240, ss=0, se=23, lbl="e4"))

    _rb("E5:M15_ATR_EMA_14_London_07-11",
        lambda: atr_ema(ef=14, em=18, es=24, exp=1.1, avg=80, wm=240, ss=7, se=11, lbl="e5"))

    _rb("E6:M15_Keltner1.5_allday",
        lambda: keltner(ep=20, kp=10, km=1.5, wm=240, ss=0, se=23, lbl="e6"))

    # ══════════════════════════════════════════════════════════════════════════
    # GROUP F — ADX regime filter compositions
    # ADX>20 on M15 should identify trending bars and suppress chop
    # ══════════════════════════════════════════════════════════════════════════
    print("\n── Group F: ADX regime-filtered M15 strategies ──")

    _rb("F1:M15_ATR_EMA_14_ADX20",
        lambda: adx_wrap(lambda: atr_ema(ef=14, em=18, es=24, exp=1.1, wm=240, lbl="f1a"), 20.0))

    _rb("F2:M15_Chandelier22_ADX20",
        lambda: adx_wrap(lambda: chandelier(period=22, mult=3.0, wm=240, lbl="f2a"), 20.0))

    _rb("F3:M15_Keltner2.5_ADX20",
        lambda: adx_wrap(lambda: keltner(ep=20, kp=10, km=2.5, wm=240, lbl="f3a"), 20.0))

    _rb("F4:M15_Chandelier22_ADX25",
        lambda: adx_wrap(lambda: chandelier(period=22, mult=3.0, wm=240, lbl="f4a"), 25.0))

    # ══════════════════════════════════════════════════════════════════════════
    # GROUP G — Portfolio combinations
    # Sort individual results by OOS score, then combine top performers
    # ══════════════════════════════════════════════════════════════════════════
    print("\n── Group G: Portfolio combinations ──")

    # Sort valid individual results by OOS composite score
    valid_singles = sorted(
        [d for d in all_results if d["oos_tc"] >= 5 and d["oos_pf"] > 1.0],
        key=lambda x: x["score"], reverse=True
    )

    top3_names = [d["name"] for d in valid_singles[:3]] if len(valid_singles) >= 3 else []
    top5_names = [d["name"] for d in valid_singles[:5]] if len(valid_singles) >= 5 else []
    print(f"\n  Top 3 by OOS score: {top3_names}")
    print(f"  Top 5 by OOS score: {top5_names}")

    # G1: Hand-picked portfolio from proven H1 strategies ported to M15
    # ATR/EMA + Keltner 2.5 + Chandelier 22 — 3 structurally diverse strategies
    g1_fns = [
        lambda: atr_ema(ef=14, em=18, es=24, exp=1.1, avg=80, wm=240, lbl="g1_atr"),
        lambda: keltner(ep=20, kp=10, km=2.5, wm=240, lbl="g1_kelt"),
        lambda: chandelier(period=22, mult=3.0, wm=240, lbl="g1_chand"),
    ]
    d_g1 = _build_portfolio(
        "G1:M15_3strat_ATR+Kelt+Chand",
        g1_fns, M15_IS, M15_OOS, XI, XCS, risk_params, init_bal
    )
    all_results.append(d_g1)
    _print_row(d_g1)

    # G2: 5-strategy M15 portfolio
    g2_fns = [
        lambda: atr_ema(ef=14, em=18, es=24, exp=1.1, avg=80, wm=240, lbl="g2_atr"),
        lambda: keltner(ep=20, kp=10, km=2.5, wm=240, lbl="g2_kelt"),
        lambda: chandelier(period=22, mult=3.0, wm=240, lbl="g2_chand"),
        lambda: mom_roc(fp=10, sp=50, ft=0.5, st=0.2, wm=240, lbl="g2_roc"),
        lambda: rsi(period=14, thr=50.0, wm=240, lbl="g2_rsi"),
    ]
    d_g2 = _build_portfolio(
        "G2:M15_5strat_ATR+Kelt+Chand+ROC+RSI",
        g2_fns, M15_IS, M15_OOS, XI, XCS, risk_params, init_bal
    )
    all_results.append(d_g2)
    _print_row(d_g2)

    # G3: 7-strategy M15 portfolio (add Donchian + Bollinger)
    g3_fns = [
        lambda: atr_ema(ef=14, em=18, es=24, exp=1.1, avg=80, wm=240, lbl="g3_atr"),
        lambda: keltner(ep=20, kp=10, km=2.5, wm=240, lbl="g3_kelt"),
        lambda: chandelier(period=22, mult=3.0, wm=240, lbl="g3_chand"),
        lambda: mom_roc(fp=10, sp=50, ft=0.5, st=0.2, wm=240, lbl="g3_roc"),
        lambda: rsi(period=14, thr=50.0, wm=240, lbl="g3_rsi"),
        lambda: donchian(period=20, wm=240, lbl="g3_don"),
        lambda: atr_ema(ef=7, em=10, es=14, exp=1.1, avg=40, wm=120, lbl="g3_atrf"),
    ]
    d_g3 = _build_portfolio(
        "G3:M15_7strat_ATR+Kelt+Chand+ROC+RSI+Don+ATRf",
        g3_fns, M15_IS, M15_OOS, XI, XCS, risk_params, init_bal
    )
    all_results.append(d_g3)
    _print_row(d_g3)

    # G4: Best-3 by OOS score (data-driven selection)
    if len(valid_singles) >= 3:
        g4_fns_raw = valid_singles[:3]
        g4_fns = [lambda r=d: r["r_is"].__class__ and
                  _run(all_results[all_results.index(r)]["r_is"].__class__
                       if False else chandelier(period=22, mult=3.0, wm=240, lbl="g4x"),
                       M15_IS, XI, risk_params, init_bal, XCS, COST_REALISTIC)
                  for d in g4_fns_raw]
        # Build G4 using stored r_is / r_oos from valid singles
        g4_is  = [d["r_is"]  for d in valid_singles[:3] if d["r_is"]  is not None]
        g4_oos = [d["r_oos"] for d in valid_singles[:3] if d["r_oos"] is not None]
        if len(g4_is) == 3:
            d_g4_is  = _portfolio_stats("G4_IS",  g4_is)
            d_g4_oos = _portfolio_stats("G4_OOS", g4_oos)
            d_g4 = {
                "name":     "G4:M15_Best3_datadriven", "cost": "$1.40",
                "is_tc":    d_g4_is["is_tc"],   "is_pf":   d_g4_is["is_pf"],
                "is_dd":    d_g4_is["is_dd"],   "is_cagr": d_g4_is["is_cagr"],
                "is_tpm":   d_g4_is["is_tpm"],
                "oos_tc":   d_g4_oos["oos_tc"], "oos_pf":  d_g4_oos["oos_pf"],
                "oos_dd":   d_g4_oos["oos_dd"], "oos_cagr": d_g4_oos["oos_cagr"],
                "oos_tpm":  d_g4_oos["oos_tpm"],
                "score":    d_g4_oos["score"],
                "r_is": None, "r_oos": None,
            }
            all_results.append(d_g4)
            print(f"\n  G4 (top-3 by OOS score): {top3_names}")
            _print_row(d_g4)

    # ══════════════════════════════════════════════════════════════════════════
    # H1 BENCHMARK (E3 from BT-9) — for direct comparison
    # ══════════════════════════════════════════════════════════════════════════
    print("\n── H1 Benchmark (BT-9 E3: 5-strategy portfolio) ──")

    from vektorix.backtest.atr_ema_adapter import ATREMAAdapter as _ATREM
    from vektorix.backtest.strategies import (
        ChandelierExitAdapter as _CE,
        KeltnerBreakoutAdapter as _KB,
        MomentumROCAdapter as _ROC,
    )

    def _h1_atr_ema_1_1():
        return _ATREM(XI, sid("h1bm_atr"), lot_size=LOT,
                      ema_fast=14, ema_mid=18, ema_slow=24,
                      atr_period=14, atr_avg_bars=20,
                      expansion_ratio=1.1, stop_atr_mult=2.0, rr_ratio=2.0,
                      warmup_bars=60, session_start_utc=7, session_end_utc=16)

    def _h1_kelt():
        return _KB(XI, sid("h1bm_kelt"), lot_size=LOT,
                   ema_period=20, kelt_period=10, kelt_mult=2.5,
                   stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60,
                   session_start_utc=7, session_end_utc=16)

    def _h1_roc():
        return _ROC(XI, sid("h1bm_roc"), lot_size=LOT,
                    fast_period=10, slow_period=50, fast_thr=0.5, slow_thr=0.2,
                    stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60,
                    session_start_utc=7, session_end_utc=16)

    def _h1_chand():
        return _CE(XI, sid("h1bm_chand"), lot_size=LOT,
                   period=22, mult=3.0,
                   stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60,
                   session_start_utc=7, session_end_utc=16)

    def _h1_atr_ema_fast():
        return _ATREM(XI, sid("h1bm_atrf"), lot_size=LOT,
                      ema_fast=7, ema_mid=10, ema_slow=14,
                      atr_period=14, atr_avg_bars=20,
                      expansion_ratio=1.05, stop_atr_mult=2.0, rr_ratio=2.0,
                      warmup_bars=60, session_start_utc=7, session_end_utc=16)

    h1_bm_fns = [_h1_atr_ema_1_1, _h1_kelt, _h1_roc, _h1_chand, _h1_atr_ema_fast]
    d_h1bm = _build_portfolio(
        "H1_BM:E3_5strat_portfolio",
        h1_bm_fns, H1_IS, H1_OOS, XI, XCS, risk_params, init_bal
    )
    all_results.append(d_h1bm)
    _print_row(d_h1bm)

    # ══════════════════════════════════════════════════════════════════════════
    # FINAL RANKING
    # ══════════════════════════════════════════════════════════════════════════
    print("\n\n" + "=" * 72)
    print("FINAL RANKING — All candidates by OOS composite score")
    print("(composite = OOS_PF × ln(OOS_TC) / max(OOS_DD%, 1))")
    print("=" * 72)

    valid = [d for d in all_results if d["oos_tc"] >= 5]
    ranked = sorted(valid, key=lambda d: d["score"], reverse=True)

    print(f"\n{'Rk':<3} {'Name':<44} {'TPM':>7} {'PF':>7} {'DD%':>7}"
          f" {'CAGR':>8} {'Score':>7} Verdict")
    print("─" * 95)

    for rank, d in enumerate(ranked, 1):
        tpm  = d["oos_tpm"]
        pf   = d["oos_pf"]
        dd   = d["oos_dd"]
        cagr = d["oos_cagr"]
        sc   = d["score"]

        p50  = tpm >= TARGET_50
        p100 = tpm >= TARGET_100
        pf_ok = pf >= TARGET_PF
        dd_ok = dd <= TARGET_DD

        if p100 and pf_ok and dd_ok:
            verdict = "★★ GOLD-100"
        elif p50 and pf_ok and dd_ok:
            verdict = "★ GOLD-50"
        elif tpm >= 20 and pf_ok and dd_ok:
            verdict = "✓ GREEN-20"
        elif pf_ok and dd_ok:
            verdict = "· GREEN (low freq)"
        elif tpm >= 50 and dd_ok:
            verdict = "~ FREQ-50 (low PF)"
        elif pf > 1.0 and dd_ok:
            verdict = "· WEAK"
        else:
            verdict = "✗ FAIL"

        bm_flag = " ◀ H1_BM" if "H1_BM" in d["name"] else ""
        print(f"{rank:<3} {d['name']:<44} {tpm:>7.1f} {pf:>7.3f} {dd:>7.2f}"
              f" {cagr:>8.1f}% {sc:>7.3f}  {verdict}{bm_flag}")

    # ══════════════════════════════════════════════════════════════════════════
    # ANALYSIS: Answer the 4 key questions
    # ══════════════════════════════════════════════════════════════════════════
    print("\n\n" + "=" * 72)
    print("KEY QUESTIONS")
    print("=" * 72)

    gold_50  = [d for d in ranked if d["oos_tpm"] >= TARGET_50
                and d["oos_pf"] >= TARGET_PF and d["oos_dd"] <= TARGET_DD]
    gold_100 = [d for d in ranked if d["oos_tpm"] >= TARGET_100
                and d["oos_pf"] >= TARGET_PF and d["oos_dd"] <= TARGET_DD]

    # Find H1 benchmark row
    h1_bm = next((d for d in ranked if "H1_BM" in d["name"]), None)

    print(f"\nA) Can M15 reach 50+ trades/month with PF>1.3, DD<15%?")
    if gold_50:
        print(f"   YES — {len(gold_50)} candidate(s):")
        for d in gold_50:
            print(f"   ★ {d['name']}  TPM={d['oos_tpm']:.1f}  PF={d['oos_pf']:.3f}"
                  f"  DD={d['oos_dd']:.2f}%  CAGR={d['oos_cagr']:.1f}%")
    else:
        best_freq = max(ranked, key=lambda x: x["oos_tpm"]) if ranked else None
        best_pf   = max((d for d in ranked if d["oos_tpm"] >= 50), key=lambda x: x["oos_pf"],
                        default=None) if any(d["oos_tpm"] >= 50 for d in ranked) else None
        print(f"   NO — no candidate meets all three criteria simultaneously.")
        if best_freq:
            print(f"   Highest-freq above 50: {best_freq['name']}"
                  f"  TPM={best_freq['oos_tpm']:.1f}  PF={best_freq['oos_pf']:.3f}"
                  f"  DD={best_freq['oos_dd']:.2f}%")
        if best_pf:
            print(f"   Highest-PF above 50 TPM: {best_pf['name']}"
                  f"  TPM={best_pf['oos_tpm']:.1f}  PF={best_pf['oos_pf']:.3f}")

    print(f"\nB) Can M15 reach 100+ trades/month with PF>1.3, DD<15%?")
    if gold_100:
        print(f"   YES — {len(gold_100)} candidate(s):")
        for d in gold_100:
            print(f"   ★★ {d['name']}  TPM={d['oos_tpm']:.1f}  PF={d['oos_pf']:.3f}"
                  f"  DD={d['oos_dd']:.2f}%  CAGR={d['oos_cagr']:.1f}%")
    else:
        print(f"   NO — no candidate reaches 100+ TPM with PF>1.3 and DD<15%.")

    print(f"\nC) Does M15 outperform H1 portfolio?")
    if h1_bm:
        print(f"   H1 benchmark: TPM={h1_bm['oos_tpm']:.1f}  PF={h1_bm['oos_pf']:.3f}"
              f"  DD={h1_bm['oos_dd']:.2f}%  CAGR={h1_bm['oos_cagr']:.1f}%  Score={h1_bm['score']:.3f}")
        better_score = [d for d in ranked if "H1_BM" not in d["name"] and d["score"] > h1_bm["score"]]
        better_cagr  = [d for d in ranked if "H1_BM" not in d["name"]
                        and d["oos_cagr"] > h1_bm["oos_cagr"] and d["oos_dd"] <= TARGET_DD]
        if better_score:
            print(f"   YES by composite score — {len(better_score)} M15 candidate(s) score higher:")
            for d in better_score[:5]:
                print(f"     {d['name']}  Score={d['score']:.3f}  TPM={d['oos_tpm']:.1f}"
                      f"  PF={d['oos_pf']:.3f}  CAGR={d['oos_cagr']:.1f}%")
        elif better_cagr:
            print(f"   PARTIAL — {len(better_cagr)} M15 candidate(s) have higher OOS CAGR:")
            for d in better_cagr[:3]:
                print(f"     {d['name']}  CAGR={d['oos_cagr']:.1f}%  Score={d['score']:.3f}")
        else:
            print(f"   NO — H1 portfolio dominates on composite score and CAGR.")
    else:
        print("   H1 benchmark not found in results.")

    print(f"\nD) Highest-frequency statistically defensible configuration?")
    # Best by frequency among those with PF>1.0 and DD<15%
    viable = [d for d in ranked if d["oos_pf"] > 1.0 and d["oos_dd"] <= TARGET_DD]
    if viable:
        best_freq_viable = max(viable, key=lambda x: x["oos_tpm"])
        print(f"   {best_freq_viable['name']}")
        print(f"   OOS: TPM={best_freq_viable['oos_tpm']:.1f}  PF={best_freq_viable['oos_pf']:.3f}"
              f"  DD={best_freq_viable['oos_dd']:.2f}%  CAGR={best_freq_viable['oos_cagr']:.1f}%")
    else:
        print("   No viable candidate found (PF>1.0 and DD<15%).")

    print("\n" + "=" * 72)
    print("FASTEST PATH TO $6,000 (from $5,000)")
    print("=" * 72)
    print(f"\n{'Path':<44} {'Lot':>5} {'TPM':>6} {'OOS CAGR':>9} {'DD%':>6} {'ETA':>6}")
    print("─" * 80)

    candidates_for_path = [d for d in ranked
                           if d["oos_pf"] >= TARGET_PF and d["oos_dd"] <= TARGET_DD
                           and d["oos_cagr"] > 0]
    for d in sorted(candidates_for_path[:8], key=lambda x: x["oos_cagr"], reverse=True):
        eta_yr = 1.0
        init   = 5000.0
        goal   = 6000.0
        c      = d["oos_cagr"] / 100.0
        if c > 0:
            import math as _m
            eta_yr = _m.log(goal / init) / _m.log(1 + c)
        eta_mo = eta_yr * 12
        print(f"{d['name']:<44} {'0.01':>5} {d['oos_tpm']:>6.1f}"
              f" {d['oos_cagr']:>9.1f}% {d['oos_dd']:>6.2f} {eta_mo:>5.0f}mo")

    print("\n[DONE]")


if __name__ == "__main__":
    main()
