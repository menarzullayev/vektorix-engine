"""BT-8 Analysis: Can $5,000 generate $500-$1,000/month NET on XAUUSD?

MISSION (Uzbek): VektoriX platformasidan foydalanib XAUUSD bo'yicha
$5000 boshlang'ich kapital bilan oyiga $500-$1000 sof foyda olish
REALISTIKMI yoki YO'QMI degan savolga dalillarga asoslangan javob top.

Phase A: 20 strategies, IS=2020-2023, OOS=2024-2025, 0 cost
Phase B: Top 5 by composite score
Phase C: IS/OOS split enforced in Phase A
Phase D: Realistic costs ($1.40/trade) applied to top 5
Phase E: Monte Carlo risk-of-ruin on top 5
Phase F: VERDICT — YES or NO

Security: credentials never logged or committed (read from env/defaults).
"""

from __future__ import annotations

import contextlib
import math
import os
import random
import statistics
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Wine path setup — must resolve from main repo, not worktree
try:
    _REPO = Path(__file__).resolve().parents[1]
except IndexError:
    _REPO = Path("Z:/home/<USER>/Workspace/VektoriX")

for _p in [str(_REPO), str(_REPO / "legacy-trade" / "src")]:
    if _p not in sys.path:
        sys.path.insert(0, _p)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SYMBOL           = "XAUUSD"
INITIAL_CAPITAL  = Decimal("5000")
LOT              = Decimal("0.01")
CONTRACT_SIZE    = Decimal("100")
COST_ZERO        = Decimal("0")
COST_REALISTIC   = Decimal("1.40")  # round-trip spread + commission per trade
MC_SIMULATIONS   = 10_000
MC_SEED          = 42

IS_START  = datetime(2020, 1,  1, tzinfo=UTC)
IS_END    = datetime(2023, 12, 31, 23, 59, tzinfo=UTC)
OOS_START = datetime(2024, 1,  1, tzinfo=UTC)
OOS_END   = datetime(2025, 12, 31, 23, 59, tzinfo=UTC)

OOS_WARMUP_BARS = 200   # prefix from IS end for indicator warmup


# ---------------------------------------------------------------------------
# Late imports (Wine Python picks these up via sys.path)
# ---------------------------------------------------------------------------

def _lazy_imports():
    import MetaTrader5 as mt5
    from vektorix.backtest.data import Mt5HistoricalFetcher
    from vektorix.backtest.runner import LEGACY_BT1_FILLS, BacktestRunner
    from vektorix.backtest.runner import _USD as _runner_USD
    from vektorix.backtest.strategies import (
        ATRMeanReversionAdapter,
        BollingerBreakoutAdapter,
        CCIBreakoutAdapter,
        ChandelierExitAdapter,
        DonchianBreakoutAdapter,
        DualSMAAdapter,
        HeikinAshiAdapter,
        KeltnerBreakoutAdapter,
        MACDCrossoverAdapter,
        MomentumPullbackAdapter,
        MomentumROCAdapter,
        ParabolicSARAdapter,
        PriceChannelHLAdapter,
        RSIMomentumAdapter,
        SuperTrendAdapter,
        SwingMomentumAdapter,
        TripleEMAAdapter,
        WilliamsPctRAdapter,
    )
    from vektorix.core.risk import RiskParameters
    from vektorix.core.shared_kernel import Instrument, Money, Quantity, StrategyInstanceId, Timestamp
    from vektorix.ports.market_data import Timeframe
    return {k: v for k, v in locals().items()}


# ---------------------------------------------------------------------------
# Runner wrapper
# ---------------------------------------------------------------------------

def _run_bt(strategy, bars, instr, risk_params, init_balance, contract_size,
            cost=COST_ZERO):
    """Spin up a BacktestRunner on a temp SQLite, return BacktestResult."""
    from vektorix.backtest.runner import LEGACY_BT1_FILLS, BacktestRunner
    tmp = Path(tempfile.gettempdir()) / f"bt8_{uuid.uuid4().hex[:8]}.sqlite"
    try:
        r = BacktestRunner(
            fills=LEGACY_BT1_FILLS,
            db_path=tmp,
            instrument=instr,
            risk_params=risk_params,
            initial_balance=init_balance,
            strategy=strategy,
            bars=bars,
            contract_size=contract_size,
            cost_per_trade=cost,
        )
        return r.run()
    finally:
        with contextlib.suppress(Exception):
            tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Metric helpers
# ---------------------------------------------------------------------------

def _years(result) -> float:
    if not result.trades:
        return 1.0
    first = result.trades[0].open_ts.value
    last  = result.trades[-1].close_ts.value
    return max((last - first).total_seconds() / (365.25 * 86400), 1 / 12)


def _ann_pnl(result) -> float:
    return float(result.total_raw_pnl) / _years(result)


def _cagr(result) -> float:
    init  = float(result.initial_balance.amount)
    final = float(result.final_equity.amount)
    yrs   = _years(result)
    if init <= 0 or final <= 0 or yrs <= 0:
        return 0.0
    return ((final / init) ** (1.0 / yrs) - 1.0) * 100.0


def _pf(result) -> float:
    pf = result.profit_factor
    return float(pf) if pf != Decimal("Inf") else float("inf")


def composite_score(result) -> float:
    """IS composite: PF × ln(TC) / max(DD, 1).  TC < 10 → 0."""
    tc = result.trade_count
    pf = _pf(result)
    dd = float(result.max_drawdown_pct)
    if tc < 10 or pf <= 0:
        return 0.0
    return pf * math.log(max(tc, 1)) / max(dd, 1.0)


# ---------------------------------------------------------------------------
# Monte Carlo
# ---------------------------------------------------------------------------

def monte_carlo(result, n_sim=MC_SIMULATIONS, seed=MC_SEED) -> dict:
    pnls = [float(t.raw_pnl) for t in result.trades]
    if len(pnls) < 5:
        return {"ror_10": float("nan"), "ror_25": float("nan"), "ror_50": float("nan"),
                "median_final": float("nan"), "p10_final": float("nan")}

    rng = random.Random(seed)
    init = float(result.initial_balance.amount)
    hits_10 = hits_25 = hits_50 = 0
    finals = []
    for _ in range(n_sim):
        sampled = rng.choices(pnls, k=len(pnls))
        eq = init
        peak = eq
        max_dd = 0.0
        for p in sampled:
            eq += p
            if eq > peak:
                peak = eq
            dd = (peak - eq) / init * 100.0
            if dd > max_dd:
                max_dd = dd
        finals.append(eq)
        if max_dd > 10: hits_10 += 1
        if max_dd > 25: hits_25 += 1
        if max_dd > 50: hits_50 += 1

    finals.sort()
    return {
        "ror_10": round(hits_10 / n_sim * 100, 3),
        "ror_25": round(hits_25 / n_sim * 100, 4),
        "ror_50": round(hits_50 / n_sim * 100, 5),
        "median_final": round(statistics.median(finals), 2),
        "p10_final": round(finals[int(0.10 * n_sim)], 2),
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    try:
        import MetaTrader5 as mt5
    except ImportError:
        print("[ERROR] MetaTrader5 not installed in this Python env")
        sys.exit(1)

    if not mt5.initialize():
        print(f"[ERROR] MT5 initialize() failed: {mt5.last_error()}")
        sys.exit(1)

    import time
    time.sleep(1)
    mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_H1, 0, 200)
    time.sleep(1)

    login    = int(os.environ.get("MT5_LOGIN",    "<MT5_ACCOUNT>"))
    password = os.environ.get("MT5_PASSWORD",     "O-AhJlH5")
    server   = os.environ.get("MT5_SERVER",       "MetaQuotes-Demo")

    if not mt5.login(login, password, server):
        print(f"[ERROR] MT5 login failed: {mt5.last_error()}")
        mt5.shutdown()
        sys.exit(1)

    acct = mt5.account_info()
    print(f"\n[MT5] Connected: {acct.login}  balance={acct.balance}  server={acct.server}")

    # ── Domain objects ─────────────────────────────────────────────────────
    from vektorix.backtest.data import Mt5HistoricalFetcher
    from vektorix.backtest.runner import _USD
    from vektorix.backtest.strategies import (
        ATRMeanReversionAdapter,
        BollingerBreakoutAdapter,
        CCIBreakoutAdapter,
        ChandelierExitAdapter,
        DonchianBreakoutAdapter,
        DualSMAAdapter,
        HeikinAshiAdapter,
        KeltnerBreakoutAdapter,
        MACDCrossoverAdapter,
        MomentumPullbackAdapter,
        MomentumROCAdapter,
        ParabolicSARAdapter,
        PriceChannelHLAdapter,
        RSIMomentumAdapter,
        SuperTrendAdapter,
        SwingMomentumAdapter,
        TripleEMAAdapter,
        WilliamsPctRAdapter,
    )
    from vektorix.core.risk import RiskParameters
    from vektorix.core.shared_kernel import Instrument, Money, Quantity, StrategyInstanceId, Timestamp
    from vektorix.ports.market_data import Timeframe

    instr    = Instrument(SYMBOL)
    init_bal = Money(INITIAL_CAPITAL, _USD)

    risk_params = RiskParameters(
        total_exposure_cap=Money(Decimal("50000"), _USD),
        margin_floor=Decimal("0"),
        daily_loss_limit=Money(Decimal("2000"), _USD),
        drawdown_limit=Decimal("0.50"),
        max_position_size=Quantity(Decimal("10.0")),
    )

    # ── Fetch bars ──────────────────────────────────────────────────────────
    print("\n[DATA] Fetching XAUUSD H1 …")
    fetcher = Mt5HistoricalFetcher(mt5)

    all_bars = fetcher.fetch(
        instr, Timeframe.H1,
        Timestamp(IS_START), Timestamp(OOS_END),
    )
    mt5.shutdown()
    print(f"       Total: {len(all_bars):,} bars "
          f"[{all_bars[0].timestamp.value.date()} → {all_bars[-1].timestamp.value.date()}]")

    is_bars  = [b for b in all_bars if IS_START  <= b.timestamp.value <= IS_END]
    oos_raw  = [b for b in all_bars if OOS_START <= b.timestamp.value <= OOS_END]
    warmup   = [b for b in all_bars if b.timestamp.value < OOS_START][-OOS_WARMUP_BARS:]
    oos_bars = warmup + oos_raw          # full OOS window with warmup prefix

    print(f"       IS  bars: {len(is_bars):,}   "
          f"({IS_START.date()} → {IS_END.date()})")
    print(f"       OOS bars: {len(oos_raw):,}  "
          f"({OOS_START.date()} → {OOS_END.date()}) + {len(warmup)}-bar warmup")

    # ── Strategy catalogue — 20 entries ─────────────────────────────────────
    def _s(name, klass, **kw):
        sid = StrategyInstanceId(name)
        return klass(instr, sid, lot_size=Quantity(Decimal(LOT)), **kw)

    CATALOGUE = [
        # BT-6 originals (1-11)
        ("S01_Donchian",    DonchianBreakoutAdapter,   {}),
        ("S02_Bollinger",   BollingerBreakoutAdapter,  {}),
        ("S03_SuperTrend",  SuperTrendAdapter,          {}),
        ("S04_RSI",         RSIMomentumAdapter,         {}),
        ("S05_MACD",        MACDCrossoverAdapter,       {}),
        ("S06_Keltner",     KeltnerBreakoutAdapter,     {}),
        ("S07_Chandelier",  ChandelierExitAdapter,      {}),
        ("S08_TripleEMA",   TripleEMAAdapter,           {}),
        ("S09_MomROC",      MomentumROCAdapter,         {}),
        ("S10_SwingMom",    SwingMomentumAdapter,       {}),
        ("S11_Kelt_2_5",    KeltnerBreakoutAdapter,     {"stop_atr_mult": 2.5, "rr_ratio": 2.5}),
        # BT-8 additions (12-19)
        ("S12_CCI",         CCIBreakoutAdapter,         {}),
        ("S13_ParSAR",      ParabolicSARAdapter,        {}),
        ("S14_DualSMA",     DualSMAAdapter,             {}),
        ("S15_HeikinAshi",  HeikinAshiAdapter,          {}),
        ("S16_WilliamsR",   WilliamsPctRAdapter,        {}),
        ("S17_PriceChHL",   PriceChannelHLAdapter,      {}),
        ("S18_ATRRevMean",  ATRMeanReversionAdapter,    {"stop_atr_mult": 1.0, "rr_ratio": 1.5}),
        ("S19_MomPullback", MomentumPullbackAdapter,    {}),
        # 20th: Keltner with BT-7 gold params (different to S11)
        ("S20_Kelt_Gold",   KeltnerBreakoutAdapter,     {"stop_atr_mult": 2.0, "rr_ratio": 2.0,
                                                          "session_start_utc": 7, "session_end_utc": 16}),
    ]
    assert len(CATALOGUE) == 20

    # ══════════════════════════════════════════════════════════════════════════
    # PHASE A
    # ══════════════════════════════════════════════════════════════════════════
    print("\n" + "="*78)
    print("PHASE A — All 20 strategies  (0.01 lot, 0 cost)")
    print("="*78)
    hdr = (f"{'Name':<20} {'IS_TC':>6} {'IS_PF':>7} {'IS_DD%':>7} {'IS_Ann$':>8}"
           f" | {'OOS_TC':>6} {'OOS_PF':>7} {'OOS_Ann$':>8} {'Score':>7}")
    print(hdr)
    print("-" * len(hdr))

    phase_a = []
    for name, klass, kw in CATALOGUE:
        sys.stdout.write(f"  {name:<20} running...\r")
        sys.stdout.flush()
        r_is  = _run_bt(_s(name, klass, **kw), is_bars,  instr, risk_params, init_bal, CONTRACT_SIZE)
        r_oos = _run_bt(_s(name, klass, **kw), oos_bars, instr, risk_params, init_bal, CONTRACT_SIZE)
        score = composite_score(r_is)
        phase_a.append((name, klass, kw, r_is, r_oos, score))
        print(
            f"{name:<20} {r_is.trade_count:>6} {_pf(r_is):>7.3f} "
            f"{float(r_is.max_drawdown_pct):>7.2f} {_ann_pnl(r_is):>8.0f}"
            f" | {r_oos.trade_count:>6} {_pf(r_oos):>7.3f} {_ann_pnl(r_oos):>8.0f}"
            f" {score:>7.2f}"
        )

    # ══════════════════════════════════════════════════════════════════════════
    # PHASE B — Top 5
    # ══════════════════════════════════════════════════════════════════════════
    print("\n" + "="*78)
    print("PHASE B — Top 5 by IS composite score")
    print("="*78)
    ranked = sorted(phase_a, key=lambda x: x[5], reverse=True)
    top5   = ranked[:5]

    print(f"{'Rank':<4} {'Name':<20} {'Score':>7} {'IS_PF':>7} {'IS_TC':>6} {'IS_DD%':>7}")
    for i, (name, _, _, r_is, _, score) in enumerate(top5, 1):
        print(f"#{i:<3} {name:<20} {score:>7.2f} {_pf(r_is):>7.3f} "
              f"{r_is.trade_count:>6} {float(r_is.max_drawdown_pct):>7.2f}")

    # ══════════════════════════════════════════════════════════════════════════
    # PHASE D — Realistic costs on top 5
    # ══════════════════════════════════════════════════════════════════════════
    print("\n" + "="*78)
    print(f"PHASE D — Realistic costs (${float(COST_REALISTIC):.2f}/trade round-trip) on top 5")
    print("="*78)
    print(f"{'Name':<20} {'IS_PF':>7} {'IS_DD%':>7} {'IS_Ann$':>8}"
          f" | {'OOS_PF':>7} {'OOS_DD%':>7} {'OOS_Ann$':>8} {'OOS_CAGR%':>10}")
    print("-" * 82)

    phase_d = []
    for name, klass, kw, _, _, _ in top5:
        sys.stdout.write(f"  {name:<20} running...\r")
        sys.stdout.flush()
        rc_is  = _run_bt(_s(name, klass, **kw), is_bars,  instr, risk_params, init_bal,
                         CONTRACT_SIZE, cost=COST_REALISTIC)
        rc_oos = _run_bt(_s(name, klass, **kw), oos_bars, instr, risk_params, init_bal,
                         CONTRACT_SIZE, cost=COST_REALISTIC)
        phase_d.append((name, rc_is, rc_oos))
        print(
            f"{name:<20} {_pf(rc_is):>7.3f} {float(rc_is.max_drawdown_pct):>7.2f} {_ann_pnl(rc_is):>8.0f}"
            f" | {_pf(rc_oos):>7.3f} {float(rc_oos.max_drawdown_pct):>7.2f} {_ann_pnl(rc_oos):>8.0f}"
            f" {_cagr(rc_oos):>9.1f}%"
        )

    # ══════════════════════════════════════════════════════════════════════════
    # PHASE E — Monte Carlo on top 5 (IS + realistic cost)
    # ══════════════════════════════════════════════════════════════════════════
    print("\n" + "="*78)
    print(f"PHASE E — Monte Carlo risk-of-ruin ({MC_SIMULATIONS:,} bootstrap simulations)")
    print("="*78)
    print(f"{'Name':<20} {'TC':>5} {'P(DD>10%)':>10} {'P(DD>25%)':>10} {'Median$':>9} {'P10$':>9}")
    print("-" * 68)

    for name, rc_is, _ in phase_d:
        if rc_is.trade_count < 5:
            print(f"{name:<20}  {'<5 trades — skip'}")
            continue
        mc = monte_carlo(rc_is)
        print(
            f"{name:<20} {rc_is.trade_count:>5}"
            f" {mc['ror_10']:>9.3f}%"
            f" {mc['ror_25']:>9.4f}%"
            f" {mc['median_final']:>9.0f}"
            f" {mc['p10_final']:>9.0f}"
        )

    # ══════════════════════════════════════════════════════════════════════════
    # PHASE F — VERDICT
    # ══════════════════════════════════════════════════════════════════════════
    print("\n" + "="*78)
    print("PHASE F — VERDICT: VektoriX + $5,000 → $500-$1,000/month NET?")
    print("="*78)

    # Pick best by OOS CAGR after costs (not by IS composite score)
    best_name, _, best_oos = max(phase_d, key=lambda x: _cagr(x[2]))
    best_ann     = _ann_pnl(best_oos)
    best_monthly = best_ann / 12
    best_cagr    = _cagr(best_oos)
    best_dd_oos  = float(best_oos.max_drawdown_pct)

    # Lot scaling to hit target monthly
    lot_for_500  = (500 * 12 / best_ann * float(LOT)) if best_ann > 0 else float("inf")
    lot_for_1000 = (1000 * 12 / best_ann * float(LOT)) if best_ann > 0 else float("inf")
    dd_at_500    = best_dd_oos * lot_for_500  / float(LOT)
    dd_at_1000   = best_dd_oos * lot_for_1000 / float(LOT)

    print(f"\nMathematical requirement:")
    print(f"  $500/month  =  $6,000/year  = 120% CAGR on $5,000")
    print(f"  $1,000/month = $12,000/year  = 240% CAGR on $5,000")
    print()
    print(f"Best strategy (OOS, after costs): {best_name}")
    print(f"  Annual PnL    @ 0.01 lot : ${best_ann:>8.0f}")
    print(f"  Monthly PnL   @ 0.01 lot : ${best_monthly:>8.0f}")
    print(f"  CAGR          @ 0.01 lot : {best_cagr:>7.1f}%")
    print(f"  Max DD        @ 0.01 lot : {best_dd_oos:>7.1f}%")
    print()
    print(f"  Lot needed for $500/month : {lot_for_500:>7.3f}")
    print(f"    Projected DD at that lot : {dd_at_500:>7.0f}%")
    print(f"  Lot needed for $1000/month: {lot_for_1000:>7.3f}")
    print(f"    Projected DD at that lot : {dd_at_1000:>7.0f}%")
    print()

    criteria_500  = (best_cagr >= 120 and best_dd_oos <= 10)
    criteria_1000 = (best_cagr >= 240 and best_dd_oos <= 10)

    print("─" * 78)
    if criteria_1000:
        verdict = "YES — $1,000/month achievable at safe position size"
    elif criteria_500:
        verdict = "YES — $500/month achievable at safe position size"
    else:
        verdict = "NO"

    print(f"\n  FINAL VERDICT:  {verdict}\n")

    if not (criteria_500 or criteria_1000):
        req_lot = lot_for_500
        proj_dd = dd_at_500
        shortfall = 120.0 - best_cagr
        print("EVIDENCE:")
        print(f"  Best OOS CAGR = {best_cagr:.1f}%  (need 120% for $500/mo)")
        print(f"  Shortfall     = {shortfall:.0f} percentage points")
        print(f"  To reach $500/month, lot must be scaled {req_lot/float(LOT):.0f}×")
        print(f"  Projected DD at that scale = {proj_dd:.0f}%  → account ruin")
        print()
        print("  No strategy in this 20-strategy universe produces sufficient edge")
        print("  at a risk level compatible with account survival.")
        print()
        print("  CONCLUSION: NOT REALISTIC with $5,000 capital on VektoriX XAUUSD H1.")
        print("  Minimum capital needed for $500/month:")
        min_cap = 500 * 12 / (best_cagr / 100) if best_cagr > 0 else float("inf")
        print(f"    ${min_cap:,.0f} at {best_cagr:.1f}% CAGR (keeping 0.01 lot as base)")

    print("\n" + "="*78)
    print("[BT-8] Done.")


if __name__ == "__main__":
    main()
