"""BT-12: DEMO Account Maximum Aggression Experiment — 24-Hour Research

MISSION: Find the highest expected-return XAUUSD configuration deployable
NOW on a demo $5,000 account for the next 24 hours.

Optimize for: E[Profit] / 24h  (NOT CAGR, NOT capital preservation)
Constraints: demo only, no martingale, no averaging down, no look-ahead

PHASES:
  A — Measure current XAUUSD H1 regime (ADX, ATR, EMA alignment)
  B — Generate candidate configs: conservative → max aggression
  C — 24h Monte Carlo (10,000 paths) per config (lot size sweep 0.01→2.00)
  D — Rank by E[profit] per 24h
  E — Deployment plan + Aggression Score (0-100)

Data source: uses actual OOS 2024-2025 trade PnL distribution from
H1 5-strategy portfolio (BT-9 E3: PF=1.504, 572 trades, 23.8 TPM).
Regime classification uses last 100 H1 bars fetched live from MT5.
"""

from __future__ import annotations

import contextlib
import math
import os
import random
import sys
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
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

ACCOUNT_BALANCE  = 5000.0
COST_PER_TRADE   = 1.40
BASELINE_LOT     = 0.01
MIN_LOT          = 0.01
LOT_STEP         = 0.01
CONTRACT_SIZE    = 100.0   # oz per standard lot

# Empirical OOS 2024-2025 trade distribution at 0.01 lot (from BT-11 Phase A)
OOS_TOTAL_TRADES = 572
OOS_MONTHS       = 24.0
OOS_TPM          = OOS_TOTAL_TRADES / OOS_MONTHS  # 23.83 trades/month

# Derived rates
TRADES_PER_DAY_HIST   = OOS_TPM / 30.44          # calendar days
TRADES_PER_HOUR_HIST  = TRADES_PER_DAY_HIST / 24  # ~0.033 trades/hour including night/weekend

# Per-strategy trade share (from BT-11 Phase A output)
STRATEGY_SHARE = {
    "ATR/EMA 1.1":       50  / OOS_TOTAL_TRADES,
    "Keltner 2.5":       89  / OOS_TOTAL_TRADES,
    "MomROC 10/50":      91  / OOS_TOTAL_TRADES,
    "Chandelier 22/3":   258 / OOS_TOTAL_TRADES,
    "ATR/EMA 1.05 fast": 84  / OOS_TOTAL_TRADES,
}

# Monte Carlo
MC_PATHS   = 10_000
random.seed(42)

# Lot sizes to sweep
LOT_SWEEP  = [0.01, 0.02, 0.05, 0.10, 0.20, 0.30, 0.50, 1.00, 1.50, 2.00]

# Aggression configs
CONFIGS = {
    "conservative":    0.01,
    "balanced":        0.05,
    "aggressive":      0.20,
    "max_aggression":  1.00,
}

IS_START  = datetime(2020, 1,  1, tzinfo=UTC)
IS_END    = datetime(2023, 12, 31, 23, 59, tzinfo=UTC)
OOS_START = datetime(2024, 1,  1, tzinfo=UTC)
OOS_END   = datetime(2025, 12, 31, 23, 59, tzinfo=UTC)
OOS_WARMUP = 400

# ─── Indicator helpers ────────────────────────────────────────────────────────

def _ema(prices: list[float], period: int) -> list[float]:
    k = 2.0 / (period + 1)
    out = [prices[0]]
    for p in prices[1:]:
        out.append(out[-1] + k * (p - out[-1]))
    return out


def _atr(highs, lows, closes, period: int) -> list[float]:
    trs = [highs[0] - lows[0]]
    for i in range(1, len(closes)):
        tr = max(highs[i] - lows[i],
                 abs(highs[i] - closes[i - 1]),
                 abs(lows[i]  - closes[i - 1]))
        trs.append(tr)
    # Wilder EMA (initial SMA)
    atr = [sum(trs[:period]) / period]
    for i in range(period, len(trs)):
        atr.append((atr[-1] * (period - 1) + trs[i]) / period)
    return atr


def _true_range(highs, lows, closes) -> list[float]:
    trs = [highs[0] - lows[0]]
    for i in range(1, len(closes)):
        trs.append(max(highs[i] - lows[i],
                       abs(highs[i] - closes[i - 1]),
                       abs(lows[i]  - closes[i - 1])))
    return trs


def _adx(highs, lows, closes, period: int = 14) -> tuple[list[float], list[float], list[float]]:
    """Returns (adx, plus_di, minus_di)."""
    n = len(closes)
    plus_dm  = [0.0] * n
    minus_dm = [0.0] * n
    for i in range(1, n):
        up   = highs[i]  - highs[i-1]
        down = lows[i-1] - lows[i]
        plus_dm[i]  = up   if up > down and up > 0   else 0.0
        minus_dm[i] = down if down > up and down > 0 else 0.0

    trs = _true_range(highs, lows, closes)

    def _wilder_smooth(vals, p):
        init = sum(vals[1:p+1])
        out  = [0.0] * p + [init]
        for i in range(p + 1, n):
            out.append(out[-1] - out[-1] / p + vals[i])
        return out

    smooth_tr   = _wilder_smooth(trs,      period)
    smooth_plus = _wilder_smooth(plus_dm,  period)
    smooth_minus= _wilder_smooth(minus_dm, period)

    plus_di  = [100.0 * (smooth_plus[i]  / smooth_tr[i] if smooth_tr[i] else 0) for i in range(n)]
    minus_di = [100.0 * (smooth_minus[i] / smooth_tr[i] if smooth_tr[i] else 0) for i in range(n)]

    dx = []
    for i in range(n):
        denom = plus_di[i] + minus_di[i]
        dx.append(100.0 * abs(plus_di[i] - minus_di[i]) / denom if denom else 0.0)

    adx_vals = [0.0] * period + [sum(dx[1:period+1]) / period]
    for i in range(period + 1, n):
        adx_vals.append((adx_vals[-1] * (period - 1) + dx[i]) / period)

    return adx_vals, plus_di, minus_di


# ─── Regime classification ────────────────────────────────────────────────────

REGIME_LABELS = {
    "strong_bull_trend":   "STRONG BULL TREND",
    "strong_bear_trend":   "STRONG BEAR TREND",
    "bull_trend":          "BULL TREND",
    "bear_trend":          "BEAR TREND",
    "ranging":             "RANGING",
    "vol_expansion":       "VOLATILITY EXPANSION",
    "vol_compression":     "VOLATILITY COMPRESSION",
    "breakout_up":         "BREAKOUT (UP)",
    "breakout_down":       "BREAKOUT (DOWN)",
}


def classify_regime(highs, lows, closes, opens) -> dict:
    n = len(closes)
    if n < 30:
        return {"regime": "unknown", "confidence": 0, "lot_multiplier": 0.5}

    adx_vals, plus_di, minus_di = _adx(highs, lows, closes)
    atr_vals   = _atr(highs, lows, closes, 14)
    atr50_vals = _atr(highs, lows, closes, 50)
    ema14 = _ema(closes, 14)
    ema18 = _ema(closes, 18)
    ema24 = _ema(closes, 24)

    # Current values
    adx  = adx_vals[-1]
    atr  = atr_vals[-1]
    atr50= atr50_vals[-1] if len(atr50_vals) >= 50 else atr
    e14  = ema14[-1]
    e18  = ema18[-1]
    e24  = ema24[-1]
    close = closes[-1]

    atr_ratio = atr / atr50 if atr50 > 0 else 1.0
    plus  = plus_di[-1]
    minus = minus_di[-1]

    # Price change over last 10 bars (in ATR units)
    momentum = (closes[-1] - closes[-10]) / atr if n >= 10 and atr > 0 else 0.0

    # Classify
    if atr_ratio > 1.8:
        regime = "vol_expansion"
        lot_mult = 0.5
        confidence = min((atr_ratio - 1.5) / 0.5 * 100, 100)
    elif atr_ratio < 0.6:
        regime = "vol_compression"
        lot_mult = 0.3
        confidence = min((0.7 - atr_ratio) / 0.2 * 100, 100)
    elif adx > 30 and plus > minus:
        regime = "strong_bull_trend"
        lot_mult = 1.5
        confidence = min((adx - 25) / 20 * 100, 100)
    elif adx > 30 and minus > plus:
        regime = "strong_bear_trend"
        lot_mult = 1.5
        confidence = min((adx - 25) / 20 * 100, 100)
    elif adx > 22 and plus > minus:
        regime = "bull_trend"
        lot_mult = 1.2
        confidence = min((adx - 20) / 15 * 100, 100)
    elif adx > 22 and minus > plus:
        regime = "bear_trend"
        lot_mult = 1.2
        confidence = min((adx - 20) / 15 * 100, 100)
    elif abs(momentum) > 3.0 and atr_ratio > 1.1:
        regime = "breakout_up" if momentum > 0 else "breakout_down"
        lot_mult = 1.3
        confidence = min(abs(momentum) / 5.0 * 100, 100)
    else:
        regime = "ranging"
        lot_mult = 0.8
        confidence = max(0, (25 - adx) / 10 * 100)

    # ATR/EMA alignment bonus
    ema_bull = e14 > e18 > e24
    ema_bear = e14 < e18 < e24
    ema_aligned = ema_bull or ema_bear

    return {
        "regime":        regime,
        "label":         REGIME_LABELS.get(regime, regime),
        "confidence":    round(confidence, 1),
        "lot_multiplier":lot_mult,
        "adx":           round(adx, 1),
        "atr":           round(atr, 2),
        "atr_ratio":     round(atr_ratio, 2),
        "ema_aligned":   ema_aligned,
        "ema_bull":      ema_bull,
        "ema_bear":      ema_bear,
        "plus_di":       round(plus, 1),
        "minus_di":      round(minus, 1),
        "momentum_atr":  round(momentum, 2),
        "close":         round(close, 2),
        "atr_abs":       round(atr, 2),
        "ema14":         round(e14, 2),
        "ema18":         round(e18, 2),
        "ema24":         round(e24, 2),
    }


# ─── Trade P&L distribution emulator ─────────────────────────────────────────

def _build_trade_distribution(oos_results) -> list[float]:
    """Extract price PnLs at 0.01 lot from actual OOS trade records."""
    trades = []
    for r in oos_results:
        for t in r.trades:
            price_pnl = float(t.raw_pnl) + COST_PER_TRADE
            trades.append(price_pnl)
    return trades


# ─── Monte Carlo engine ───────────────────────────────────────────────────────

def _poisson_sample(lam: float) -> int:
    """Sample from Poisson distribution using Knuth algorithm."""
    if lam <= 0:
        return 0
    L = math.exp(-lam)
    k = 0
    p = 1.0
    while p > L:
        k += 1
        p *= random.random()
    return k - 1


def _run_24h_mc(price_pnls: list[float], account: float, lot: float,
                lambda_24h: float, n_paths: int = MC_PATHS) -> dict:
    """
    24-hour Monte Carlo.
    lambda_24h: expected number of portfolio trades in next 24h.
    """
    if not price_pnls:
        return {}

    hit_profit = [0.0, 100.0, 200.0, 500.0, 1000.0, 2000.0]
    hit_counts  = [0] * len(hit_profit)
    ruin_count  = 0
    profits     = []
    max_dds     = []
    exposures   = []

    lot_scale = lot / BASELINE_LOT

    for _ in range(n_paths):
        n_trades   = _poisson_sample(lambda_24h)
        equity     = account
        peak       = equity
        max_dd_pct = 0.0
        path_profit= 0.0
        hit_mask   = [False] * len(hit_profit)

        for _ in range(n_trades):
            base_pnl  = random.choice(price_pnls)
            trade_pnl = base_pnl * lot_scale - COST_PER_TRADE
            equity   += trade_pnl
            path_profit += trade_pnl

            if equity > peak:
                peak = equity
            dd_pct = (peak - equity) / account * 100.0 if account > 0 else 0.0
            if dd_pct > max_dd_pct:
                max_dd_pct = dd_pct

            if equity <= 0.0:
                ruin_count += 1
                equity = 0.0
                break

            for i, thr in enumerate(hit_profit):
                if not hit_mask[i] and path_profit >= thr:
                    hit_counts[i] += 1
                    hit_mask[i] = True

        profits.append(path_profit)
        max_dds.append(max_dd_pct)
        exposures.append(n_trades)

    profits.sort()
    max_dds.sort()

    # Max single-trade loss at this lot
    max_single_loss = max(abs(p) for p in price_pnls if p < 0) * lot_scale + COST_PER_TRADE
    # Max simultaneous exposure (5 strategies at lot each)
    max_exposure = 5 * lot * CONTRACT_SIZE  # oz

    return {
        "lot":           lot,
        "lambda_24h":    lambda_24h,
        "p_ruin":        ruin_count / n_paths,
        "e_profit":      sum(profits) / n_paths,
        "e_trades":      sum(exposures) / n_paths,
        "median_profit": profits[n_paths // 2],
        "p25_profit":    profits[n_paths // 4],
        "p75_profit":    profits[3 * n_paths // 4],
        "p_no_trade":    _poisson_prob(0, lambda_24h),
        "e_max_dd_pct":  sum(max_dds) / n_paths,
        "p90_max_dd":    max_dds[int(0.90 * n_paths)],
        "p99_max_dd":    max_dds[int(0.99 * n_paths)],
        "max_single_loss": max_single_loss,
        "max_exposure_oz": max_exposure,
        "p_hit":         [c / n_paths for c in hit_counts],
        "hit_thresholds":hit_profit,
    }


def _poisson_prob(k: int, lam: float) -> float:
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


# ─── Runner wrapper ───────────────────────────────────────────────────────────

def _run(strategy, bars, instr, risk_p, init_bal, cs, cost=Decimal("0")):
    from vektorix.backtest.runner import LEGACY_BT1_FILLS, BacktestRunner
    tmp = Path(tempfile.gettempdir()) / f"bt12_{uuid.uuid4().hex[:8]}.sqlite"
    try:
        r = BacktestRunner(
            fills=LEGACY_BT1_FILLS,
            db_path=tmp, instrument=instr, risk_params=risk_p,
            initial_balance=init_bal, strategy=strategy, bars=bars,
            contract_size=cs, cost_per_trade=cost,
        )
        return r.run()
    finally:
        with contextlib.suppress(Exception):
            tmp.unlink(missing_ok=True)


# ─── Formatting helpers ───────────────────────────────────────────────────────

def _pm(x): return f"{x:+.2f}" if x != 0 else "$0.00"
def _pct(x): return f"{x*100:.1f}%" if x is not None else "—"
def _pp(x):  return f"${x:.2f}"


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
    print(f"\n[MT5] {acct.login}  balance={acct.balance:.2f}  server={acct.server}")
    account_balance = float(acct.balance) if acct else ACCOUNT_BALANCE

    # ─── Domain imports ──────────────────────────────────────────────────────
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
    init_bal = Money(Decimal(str(ACCOUNT_BALANCE)), _USD)
    XI       = Instrument("XAUUSD")
    XCS      = Decimal("100")
    LOT      = Quantity(Decimal("0.01"))
    sid      = StrategyInstanceId

    risk_params = RiskParameters(
        total_exposure_cap=Money(Decimal("100000"), _USD),
        margin_floor=Decimal("0"),
        daily_loss_limit=Money(Decimal("5000"), _USD),
        drawdown_limit=Decimal("0.99"),
        max_position_size=Quantity(Decimal("100.0")),
    )

    # ═══════════════════════════════════════════════════════════════════════
    # PHASE A — Current Market Regime
    # ═══════════════════════════════════════════════════════════════════════
    print("\n" + "="*72)
    print("PHASE A — Current XAUUSD H1 Market Regime")
    print("="*72)

    now_utc   = datetime.now(UTC)
    print(f"  Timestamp UTC:  {now_utc.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Day of week:    {now_utc.strftime('%A')}")

    # Fetch last 150 H1 bars for regime calculation
    raw_recent = mt5.copy_rates_from_pos("XAUUSD", mt5.TIMEFRAME_H1, 0, 150)
    if raw_recent is None or len(raw_recent) < 30:
        print("[WARN] Could not fetch recent bars — using default regime")
        regime = {"regime": "ranging", "label": "RANGING (DEFAULT)", "confidence": 50,
                  "lot_multiplier": 0.8, "adx": 20, "atr": 15, "atr_ratio": 1.0,
                  "ema_aligned": False, "ema_bull": False, "ema_bear": False,
                  "plus_di": 20, "minus_di": 20, "momentum_atr": 0,
                  "close": 3000, "atr_abs": 15, "ema14": 3000, "ema18": 3000, "ema24": 3000}
    else:
        highs  = [float(r["high"])  for r in raw_recent]
        lows   = [float(r["low"])   for r in raw_recent]
        closes = [float(r["close"]) for r in raw_recent]
        opens  = [float(r["open"])  for r in raw_recent]
        regime = classify_regime(highs, lows, closes, opens)

    r = regime
    print(f"\n  ┌─ REGIME CLASSIFICATION ─────────────────────────────────┐")
    print(f"  │  Regime:        {r['label']:<42}│")
    print(f"  │  Confidence:    {r['confidence']:>5.1f}%                                   │")
    print(f"  │  Lot multiplier:{r['lot_multiplier']:>5.1f}×                                    │")
    print(f"  │─────────────────────────────────────────────────────────│")
    print(f"  │  ADX(14):       {r['adx']:>6.1f}  (+DI: {r['plus_di']:.1f}  -DI: {r['minus_di']:.1f})          │")
    print(f"  │  ATR(14):       {r['atr']:>6.2f}  (vs ATR50: ratio {r['atr_ratio']:.2f}×)           │")
    print(f"  │  EMA aligned:   {'YES — ' + ('BULL' if r['ema_bull'] else 'BEAR') if r['ema_aligned'] else 'NO — mixed':>42}│")
    print(f"  │  EMA14/18/24:   {r['ema14']:.2f} / {r['ema18']:.2f} / {r['ema24']:.2f}                 │")
    print(f"  │  Momentum(10h): {r['momentum_atr']:>+5.2f}× ATR                               │")
    print(f"  │  Close:         ${r['close']:.2f}                                   │")
    print(f"  └─────────────────────────────────────────────────────────┘")

    # Market hours check
    hour = now_utc.hour
    weekday = now_utc.weekday()  # 0=Mon, 6=Sun
    market_open = weekday < 5 and not (weekday == 4 and hour >= 21) and not (weekday == 6)
    active_session = 7 <= hour <= 20  # London + NY overlap

    print(f"\n  Market open:     {'YES' if market_open else 'NO (weekend/closed)'}")
    print(f"  Active session:  {'YES (07-20 UTC)' if active_session else 'LOW ACTIVITY'}")

    # Regime-based expected trade rate adjustment
    regime_trade_mult = {
        "strong_bull_trend": 1.3,
        "strong_bear_trend": 1.3,
        "bull_trend":        1.1,
        "bear_trend":        1.1,
        "ranging":           0.8,
        "vol_expansion":     0.6,
        "vol_compression":   0.5,
        "breakout_up":       1.2,
        "breakout_down":     1.2,
    }.get(r["regime"], 1.0)

    # Expected trades in next 24h (regime-adjusted, market-open adjusted)
    lambda_raw     = TRADES_PER_DAY_HIST
    lambda_regime  = lambda_raw * regime_trade_mult
    lambda_session = lambda_regime * (1.0 if market_open else 0.3)
    lambda_24h     = lambda_session

    print(f"\n  Expected trades (24h):")
    print(f"    Historical rate:     {lambda_raw:.2f} trades/24h")
    print(f"    Regime adjustment:   ×{regime_trade_mult:.1f}")
    print(f"    Market-open factor:  ×{1.0 if market_open else 0.3:.1f}")
    print(f"    → Lambda 24h:        {lambda_24h:.2f} trades expected")
    print(f"    P(0 trades):         {_poisson_prob(0, lambda_24h)*100:.1f}%")
    print(f"    P(1 trade):          {_poisson_prob(1, lambda_24h)*100:.1f}%")
    print(f"    P(2+ trades):        {(1-_poisson_prob(0,lambda_24h)-_poisson_prob(1,lambda_24h))*100:.1f}%")

    # ═══════════════════════════════════════════════════════════════════════
    # Fetch OOS data + run E3 portfolio to get trade distribution
    # ═══════════════════════════════════════════════════════════════════════
    print(f"\n  Fetching OOS trade distribution (BT-9 E3 GOLD, 2024-2025)…")
    all_bars = fetcher.fetch(XI, Timeframe.H1,
                             Timestamp(IS_START), Timestamp(OOS_END))
    oos_raw  = [b for b in all_bars if OOS_START <= b.timestamp.value <= OOS_END]
    prefix   = [b for b in all_bars if b.timestamp.value < OOS_START][-OOS_WARMUP:]
    H1_OOS   = prefix + oos_raw

    def _atr_ema(exp=1.1, ef=14, em=18, es=24):
        return ATREMAAdapter(XI, sid(f"atr{exp}{ef}"), lot_size=LOT,
                             expansion_ratio=exp, ema_fast=ef, ema_mid=em, ema_slow=es,
                             atr_period=14, atr_avg_bars=20, stop_atr_mult=2.0, rr_ratio=2.0,
                             warmup_bars=60, session_start_utc=7, session_end_utc=16)
    def _keltner(): return KeltnerBreakoutAdapter(XI, sid("kelt"), lot_size=LOT,
                                                   stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60)
    def _chand():   return ChandelierExitAdapter(XI, sid("chand"), lot_size=LOT)
    def _roc():     return MomentumROCAdapter(XI, sid("roc"), lot_size=LOT, fast_period=10,
                                              slow_period=50, fast_thr=0.5, slow_thr=0.2,
                                              stop_atr_mult=2.0, rr_ratio=2.0, warmup_bars=60)

    e3_fns = [
        ("ATR/EMA 1.1",       lambda: _atr_ema(1.1)),
        ("Keltner 2.5",       lambda: _keltner()),
        ("MomROC 10/50",      lambda: _roc()),
        ("Chandelier 22/3",   lambda: _chand()),
        ("ATR/EMA 1.05 fast", lambda: _atr_ema(1.05, 7, 10, 14)),
    ]

    oos_results = []
    strat_data  = []
    for name, fn in e3_fns:
        sys.stdout.write(f"    {name:<22} … ")
        sys.stdout.flush()
        res = _run(fn(), H1_OOS, XI, risk_params, init_bal, XCS, Decimal(str(COST_PER_TRADE)))
        oos_results.append(res)
        strat_data.append((name, res))
        pf = float(res.profit_factor) if res.profit_factor != Decimal("Inf") else float("inf")
        print(f"TC={res.trade_count:>4}  PF={pf:.3f}  PnL=${float(res.total_raw_pnl):+.2f}")

    mt5.shutdown()
    print("[MT5] Terminal released.")

    price_pnls = _build_trade_distribution(oos_results)

    if not price_pnls:
        print("[ERROR] No trades in distribution — cannot proceed")
        sys.exit(1)

    winning = [p for p in price_pnls if p > 0]
    losing  = [p for p in price_pnls if p <= 0]
    avg_win  = sum(winning) / len(winning) if winning else 0.0
    avg_loss = abs(sum(losing) / len(losing)) if losing else 0.0
    win_rate = len(winning) / len(price_pnls)
    ev_trade = sum(price_pnls) / len(price_pnls) - COST_PER_TRADE  # net EV per trade at 0.01 lot

    print(f"\n  Trade distribution (at {BASELINE_LOT} lot):")
    print(f"    N={len(price_pnls)}  WR={win_rate*100:.1f}%  AvgW=${avg_win:.2f}  AvgL=${avg_loss:.2f}  EV=${ev_trade:.2f}/trade")

    # ═══════════════════════════════════════════════════════════════════════
    # PHASE B + C — 24h Monte Carlo across all lot sizes
    # ═══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*72}")
    print(f"PHASE B+C — 24h Monte Carlo ({MC_PATHS:,} paths per config)")
    print(f"Account: ${account_balance:.0f}  |  Lambda(24h): {lambda_24h:.2f} trades")
    print(f"{'='*72}")

    print(f"\n{'Lot':>5} {'E[Trades]':>10} {'E[Profit]':>10} {'Median':>8} {'P25':>8} {'P75':>8} "
          f"{'E[MaxDD]':>9} {'P90DD':>7} {'P(Ruin)':>8} {'MaxLoss':>10}")
    print("─" * 100)

    mc_results = {}
    for lot in LOT_SWEEP:
        mc = _run_24h_mc(price_pnls, account_balance, lot, lambda_24h)
        mc_results[lot] = mc
        print(
            f"  {lot:>5.2f} {mc['e_trades']:>10.2f} {mc['e_profit']:>+10.2f} "
            f"{mc['median_profit']:>+8.2f} {mc['p25_profit']:>+8.2f} {mc['p75_profit']:>+8.2f} "
            f"{mc['e_max_dd_pct']:>8.1f}% {mc['p90_max_dd']:>6.1f}% "
            f"{mc['p_ruin']*100:>7.1f}% {mc['max_single_loss']:>10.2f}"
        )

    # ═══════════════════════════════════════════════════════════════════════
    # PHASE D — Candidate config comparison
    # ═══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*72}")
    print("PHASE D — Aggression Configuration Comparison")
    print(f"{'='*72}")

    # Regime-adjusted lots
    base_lot_adj = lambda lot: max(MIN_LOT, round(lot * r["lot_multiplier"] / LOT_STEP) * LOT_STEP)

    cfg_results = {}
    for cfg_name, base_lot in CONFIGS.items():
        adj_lot = base_lot_adj(base_lot)
        mc = _run_24h_mc(price_pnls, account_balance, adj_lot, lambda_24h)
        cfg_results[cfg_name] = (adj_lot, mc)

    print(f"\n{'Config':<20} {'Lot':>5} {'E[Profit]':>10} {'P(>$0)':>8} {'P(>$100)':>9} {'P(>$500)':>9} "
          f"{'E[MaxDD]':>9} {'P99DD%':>7} {'P(Ruin)':>8} {'Score':>7}")
    print("─" * 108)

    for cfg_name, (lot, mc) in cfg_results.items():
        p_pos   = sum(1 for _ in range(1)) / 1  # placeholder, computed below
        # P(profit > $X) from hit thresholds
        p_pos   = mc["p_hit"][0]   # P(profit >= 0)
        p_100   = mc["p_hit"][2]   # P(profit >= 100)
        p_500   = mc["p_hit"][4]   # P(profit >= 500)
        # Aggression score component: E[profit] / E[max_dd_pct] × (1 - P(ruin))
        score_num = mc["e_profit"] * (1 - mc["p_ruin"])
        score_den = max(mc["e_max_dd_pct"], 0.01)
        agg_score = round(score_num / score_den, 2) if mc["e_profit"] > 0 else 0.0
        print(
            f"  {cfg_name:<20} {lot:>5.2f} {mc['e_profit']:>+10.2f} {_pct(p_pos):>8} "
            f"{_pct(p_100):>9} {_pct(p_500):>9} "
            f"{mc['e_max_dd_pct']:>8.1f}% {mc['p99_max_dd']:>6.1f}% "
            f"{mc['p_ruin']*100:>7.1f}% {agg_score:>7.2f}"
        )

    # ═══════════════════════════════════════════════════════════════════════
    # PHASE D — Optimal lot (maximize E[profit] subject to P(ruin) < threshold)
    # ═══════════════════════════════════════════════════════════════════════
    print(f"\n── D1: Optimal lot by E[profit] (unconstrained) ──")
    best_ep   = max(LOT_SWEEP, key=lambda l: mc_results[l]["e_profit"])
    print(f"  Maximum E[profit] at: {best_ep:.2f} lot  →  E[profit]=${mc_results[best_ep]['e_profit']:.2f}")

    print(f"\n── D2: Optimal lot by E[profit] subject to P(ruin) < 5% ──")
    safe_lots = [l for l in LOT_SWEEP if mc_results[l]["p_ruin"] < 0.05]
    if safe_lots:
        best_safe = max(safe_lots, key=lambda l: mc_results[l]["e_profit"])
        print(f"  Best safe lot: {best_safe:.2f}  →  E[profit]=${mc_results[best_safe]['e_profit']:.2f}  P(ruin)={mc_results[best_safe]['p_ruin']*100:.1f}%")
    else:
        print(f"  No lot achieves P(ruin)<5% in 24h — min risk lot: {LOT_SWEEP[0]:.2f}")
        best_safe = LOT_SWEEP[0]

    print(f"\n── D3: Optimal lot by E[profit] subject to P(ruin) < 20% ──")
    moderate_lots = [l for l in LOT_SWEEP if mc_results[l]["p_ruin"] < 0.20]
    if moderate_lots:
        best_mod = max(moderate_lots, key=lambda l: mc_results[l]["e_profit"])
        print(f"  Best moderate lot: {best_mod:.2f}  →  E[profit]=${mc_results[best_mod]['e_profit']:.2f}  P(ruin)={mc_results[best_mod]['p_ruin']*100:.1f}%")
    else:
        best_mod = LOT_SWEEP[0]

    # ═══════════════════════════════════════════════════════════════════════
    # PHASE E — Deployment Plan
    # ═══════════════════════════════════════════════════════════════════════
    print(f"\n{'='*72}")
    print("PHASE E — 24-HOUR DEPLOYMENT PLAN")
    print(f"{'='*72}")

    # Choose the "max aggression" lot that still has meaningful expected profit
    # Without loss constraint: always use maximum
    max_agg_lot  = 1.00  # human-scale max (can open without margin issues on demo)
    mc_max       = mc_results.get(max_agg_lot, mc_results[LOT_SWEEP[-1]])
    mc_bal       = mc_results[best_mod]
    mc_con       = mc_results[0.01]

    print(f"""
  ┌─────────────────────────────────────────────────────────────────┐
  │  STRATEGY:  H1 5-Strategy Portfolio (BT-9 E3 GOLD)             │
  │  Instrument: XAUUSD H1                                          │
  │  Account:   ${account_balance:.0f} (demo)                              │
  │  Regime:    {r['label']:<55}│
  │  ADX:       {r['adx']:.1f}  |  ATR: {r['atr']:.2f}  |  EMA aligned: {'YES' if r['ema_aligned'] else 'NO'}           │
  └─────────────────────────────────────────────────────────────────┘

  RECOMMENDED CONFIGURATIONS (regime-adjusted lot = ×{r['lot_multiplier']:.1f}):

  1) CONSERVATIVE    0.01 lot × 5 strategies (5 concurrent max)
     E[profit 24h]:  ${mc_con['e_profit']:+.2f}
     E[max DD]:      {mc_con['e_max_dd_pct']:.1f}%  (P99: {mc_con['p99_max_dd']:.1f}%)
     P(ruin):        {mc_con['p_ruin']*100:.1f}%
     Max single loss:${mc_con['max_single_loss']:.2f}
     P(>$100 profit):   {mc_con['p_hit'][2]*100:.1f}%

  2) BALANCED        {best_mod:.2f} lot × 5 strategies (regime-adjusted)
     E[profit 24h]:  ${mc_bal['e_profit']:+.2f}
     E[max DD]:      {mc_bal['e_max_dd_pct']:.1f}%  (P99: {mc_bal['p99_max_dd']:.1f}%)
     P(ruin):        {mc_bal['p_ruin']*100:.1f}%
     Max single loss:${mc_bal['max_single_loss']:.2f}
     P(>$100 profit):   {mc_bal['p_hit'][2]*100:.1f}%

  3) MAX AGGRESSION  {max_agg_lot:.2f} lot × 5 strategies
     E[profit 24h]:  ${mc_max['e_profit']:+.2f}
     E[max DD]:      {mc_max['e_max_dd_pct']:.1f}%  (P99: {mc_max['p99_max_dd']:.1f}%)
     P(ruin):        {mc_max['p_ruin']*100:.1f}%
     Max single loss:${mc_max['max_single_loss']:.2f}
     P(>$100 profit):   {mc_max['p_hit'][2]*100:.1f}%
     P(>$500 profit):   {mc_max['p_hit'][4]*100:.1f}%
     P(>$1000 profit):  {mc_max['p_hit'][5]*100:.1f}%
     Max exposure:   {mc_max['max_exposure_oz']:.0f} oz ({max_agg_lot*5:.0f} lots total)
""")

    print(f"  POSITION SIZING MODEL:")
    print(f"    Base lot:          {max_agg_lot:.2f}/strategy")
    print(f"    Regime multiplier: ×{r['lot_multiplier']:.1f} (current: {r['label']})")
    print(f"    Regime-adj lot:    {min(max_agg_lot * r['lot_multiplier'], 2.0):.2f}")
    print(f"    Max simultaneous:  5 positions (one per strategy, independent)")
    print(f"    Total max exposure:{5 * max_agg_lot * r['lot_multiplier'] * CONTRACT_SIZE:.0f} oz")

    print(f"\n  STRATEGY MIX (expected 24h trade share):")
    for name, _ in strat_data:
        share = STRATEGY_SHARE.get(name, 1/5)
        expected_trades_24h = lambda_24h * share * 5  # each strategy gets own lambda
        print(f"    {name:<22}  {share*100:.0f}%  ~{expected_trades_24h:.2f} trades/24h")

    print(f"\n  WORST CASE SCENARIO (24h, 1.00 lot/strategy):")
    print(f"    Max possible loss:   ${mc_max['max_single_loss'] * 5:.2f} (all 5 strategies SL in 1 bar)")
    print(f"    P99 max drawdown:    {mc_max['p99_max_dd']:.1f}%  (${account_balance * mc_max['p99_max_dd']/100:.0f})")
    print(f"    Realistic worst:     P90 DD = {mc_max['p90_max_dd']:.1f}%  (${account_balance * mc_max['p90_max_dd']/100:.0f})")

    print(f"\n  EXPECTED GAIN (24h):")
    print(f"    Conservative (0.01): ${mc_con['e_profit']:+.2f}  (median: ${mc_con['median_profit']:+.2f})")
    print(f"    Balanced ({best_mod:.2f}):    ${mc_bal['e_profit']:+.2f}  (median: ${mc_bal['median_profit']:+.2f})")
    print(f"    Max agg (1.00):      ${mc_max['e_profit']:+.2f}  (median: ${mc_max['median_profit']:+.2f})")

    # ─── 24-Hour Aggression Score ─────────────────────────────────────────
    # Score 0-100 based on:
    # - Regime clarity (0-25 pts)
    # - EV per expected trade (0-25 pts)
    # - Market hours (0-15 pts)
    # - Max E[profit]/DD ratio at 1.00 lot (0-25 pts)
    # - Strategy confidence from OOS PF (0-10 pts)

    regime_score  = min(r["confidence"] / 100 * 25, 25) if r["regime"] in [
        "strong_bull_trend", "strong_bear_trend", "bull_trend", "bear_trend",
        "breakout_up", "breakout_down"] else min(r["confidence"] / 100 * 10, 10)

    ev_score      = min(ev_trade / 5.0 * 25, 25) if ev_trade > 0 else 0
    hours_score   = 15 if active_session else (8 if market_open else 3)
    ep_dd_ratio   = mc_max["e_profit"] / max(mc_max["e_max_dd_pct"] * account_balance / 100, 1.0)
    ep_dd_score   = min(ep_dd_ratio * 25, 25) if mc_max["e_profit"] > 0 else 0
    oos_pf        = sum(float(r.profit_factor) if r.profit_factor != Decimal("Inf") else 2.0
                       for _, r in strat_data) / len(strat_data)
    pf_score      = min((oos_pf - 1.0) / 1.0 * 10, 10) if oos_pf > 1.0 else 0

    aggression_score = round(regime_score + ev_score + hours_score + ep_dd_score + pf_score, 1)

    print(f"\n{'='*72}")
    print(f"24-HOUR AGGRESSION SCORE:  {aggression_score:.0f} / 100")
    print(f"{'='*72}")
    print(f"  Components:")
    print(f"    Regime clarity:      {regime_score:.1f}/25  ({r['label']})")
    print(f"    EV per trade:        {ev_score:.1f}/25  (${ev_trade:.2f}/trade at 0.01 lot)")
    print(f"    Market hours:        {hours_score:.1f}/15  ({'ACTIVE' if active_session else 'QUIET'})")
    print(f"    E[profit]/DD ratio:  {ep_dd_score:.1f}/25  ({ep_dd_ratio:.3f})")
    print(f"    OOS PF confidence:   {pf_score:.1f}/10  (avg PF={oos_pf:.3f})")

    # Score interpretation
    if aggression_score >= 70:
        score_label = "DEPLOY MAXIMUM AGGRESSION"
    elif aggression_score >= 50:
        score_label = "DEPLOY AGGRESSIVE"
    elif aggression_score >= 30:
        score_label = "DEPLOY BALANCED"
    else:
        score_label = "DEPLOY CONSERVATIVE or WAIT"

    print(f"\n  Verdict:  {score_label}")

    # ─── Personal recommendation ──────────────────────────────────────────
    print(f"\n{'='*72}")
    print("PERSONAL RECOMMENDATION:")
    print(f"{'='*72}")

    # Find the lot size with best E[profit] but P99 DD < 50%
    optimal_lots = [(l, mc_results[l]) for l in LOT_SWEEP
                    if mc_results[l]["p99_max_dd"] < 50.0]
    if optimal_lots:
        best_rec = max(optimal_lots, key=lambda x: x[1]["e_profit"])
        rec_lot, rec_mc = best_rec
    else:
        rec_lot = 0.10
        rec_mc  = mc_results[0.10]

    print(f"""
  If this were my own DEMO account, I would deploy:

  CONFIGURATION: H1 5-strategy portfolio at {rec_lot:.2f} lot per strategy

  Reasoning:
  1. The H1 E3 portfolio has OOS PF={oos_pf:.3f} over 24 months — the edge is real.
  2. In a 24h window, expected {lambda_24h:.1f} trades. Each trade at {rec_lot:.2f} lot
     has E[profit] ≈ ${ev_trade * (rec_lot/BASELINE_LOT):.2f}.
  3. E[total profit 24h] = ${rec_mc['e_profit']:.2f}  (P75: ${rec_mc['p75_profit']:.2f})
  4. P99 max drawdown = {rec_mc['p99_max_dd']:.1f}%  (${account_balance * rec_mc['p99_max_dd']/100:.0f})
     — still leaves ${account_balance * (1 - rec_mc['p99_max_dd']/100):.0f} intact at worst.
  5. Current regime: {r['label']} — {'ATR/EMA strategies should perform best' if r['ema_aligned'] else 'Chandelier/Keltner may outperform'}.
  6. P(profit > $100 in 24h) = {rec_mc['p_hit'][2]*100:.1f}% at this lot.

  What I would NOT do:
  - Use fractional compounding (shown in BT-11 to hurt survival)
  - Use M15 strategies (all fail OOS, BT-10 confirmed)
  - Exceed {rec_lot:.2f} lot unless the regime scores above 70/100

  Maximum defensible configuration for this exact moment:
  → 5 strategies × {rec_lot:.2f} lot = {5*rec_lot:.2f} total lots
  → Max simultaneous exposure = {5*rec_lot*CONTRACT_SIZE:.0f} oz XAUUSD
  → Expected 24h P&L range: ${rec_mc['p25_profit']:.0f} to ${rec_mc['p75_profit']:.0f}
""")

    print("[DONE]")


if __name__ == "__main__":
    main()
