#!/usr/bin/env python3
"""BT-5: ATR/EMA State Machine — cost-adjusted replay (spread + commission + slippage).

Adds realistic transaction costs to the BT-4 winner strategy to measure
post-cost PF and DD.  Default cost model for XAUUSD 0.01 lot:
  Spread (round-trip) : $0.25  (0.25 USD/oz × 1 oz, major broker normal hours)
  Commission (R/T)    : $0.10  (typical CFD: $5/standard lot × 0.01)
  Slippage (R/T)      : $0.35  (bar-close model; intrabar gap est.)
  Total               : $0.70 per trade  (--cost-per-trade default)

If PF > 1.5 and DD < 10% after costs → Founder Demo Pilot ready.
"""

from __future__ import annotations

import argparse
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


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="BT-5 ATR/EMA Cost-Adjusted Replay")
    p.add_argument("--from", dest="start", default="2020-01-01")
    p.add_argument("--to",   dest="end",   default="2025-12-31")
    p.add_argument("--balance",          type=str,   default="5000")
    p.add_argument("--contract-size",    type=str,   default="100")
    p.add_argument("--drawdown-limit",   type=str,   default="0.20")
    p.add_argument("--daily-loss-limit", type=str,   default="500")
    p.add_argument("--expansion-ratio",  type=float, default=1.1)
    p.add_argument("--rr-ratio",         type=float, default=2.0)
    p.add_argument("--stop-atr-mult",    type=float, default=2.0)
    p.add_argument("--cost-per-trade",   type=str,   default="0.70",
                   help="Round-trip cost USD per trade: spread+commission+slippage (default 0.70)")
    p.add_argument("--cost-optimistic",  action="store_true",
                   help="Use optimistic cost: $0.35/trade (tight spread, no slippage)")
    p.add_argument("--cost-pessimistic", action="store_true",
                   help="Use pessimistic cost: $1.50/trade (wide spread + news slippage)")
    return p.parse_args()


def main() -> None:
    args = _parse_args()

    cost_per_trade = Decimal(args.cost_per_trade)
    if args.cost_optimistic:
        cost_per_trade = Decimal("0.35")
    elif args.cost_pessimistic:
        cost_per_trade = Decimal("1.50")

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
    from vektorix.backtest.runner import _USD, LEGACY_BT1_FILLS, BacktestRunner
    from vektorix.core.risk import RiskParameters
    from vektorix.core.shared_kernel import (
        Instrument,
        Money,
        Quantity,
        StrategyInstanceId,
        Timestamp,
    )
    from vektorix.ports.market_data import Timeframe

    start_dt = datetime.strptime(args.start, "%Y-%m-%d").replace(tzinfo=UTC)
    end_dt   = datetime.strptime(args.end,   "%Y-%m-%d").replace(tzinfo=UTC)
    start_ts = Timestamp(start_dt)
    end_ts   = Timestamp(end_dt)
    initial_balance = Money(Decimal(args.balance), _USD)
    contract_size   = Decimal(args.contract_size)

    xauusd = Instrument("XAUUSD")
    sid    = StrategyInstanceId("atr-ema-bt5")

    print(f"\n{'='*60}")
    print("  BT-5: ATR/EMA State Machine — Cost-Adjusted — XAUUSD")
    print(f"  {args.start} -> {args.end}")
    print(f"  Initial: ${initial_balance.amount:,.2f}  contract_size: {contract_size}")
    print(f"  Expansion={args.expansion_ratio}×  SL={args.stop_atr_mult}×ATR  TP={args.stop_atr_mult*args.rr_ratio:.1f}×ATR")
    print(f"  Cost per trade: ${cost_per_trade:.2f} (spread+commission+slippage)")
    print(f"{'='*60}\n")

    fetcher = Mt5HistoricalFetcher(mt5)
    print("Fetching H1 bars...")
    h1_bars = fetcher.fetch(xauusd, Timeframe.H1, start_ts, end_ts)
    mt5.shutdown()

    if not h1_bars:
        print("ERROR: No H1 bars returned.")
        sys.exit(1)

    print(f"  H1: {len(h1_bars):,} bars")
    print(f"  Period: {h1_bars[0].timestamp.value.date()} -> {h1_bars[-1].timestamp.value.date()}")

    adapter = ATREMAAdapter(
        xauusd, sid,
        lot_size=Quantity(Decimal("0.01")),
        expansion_ratio=args.expansion_ratio,
        stop_atr_mult=args.stop_atr_mult,
        rr_ratio=args.rr_ratio,
        warmup_bars=60,
    )

    risk_params = RiskParameters(
        total_exposure_cap=Money(initial_balance.amount * 2, _USD),
        margin_floor=Decimal("0"),
        daily_loss_limit=Money(Decimal(args.daily_loss_limit), _USD),
        drawdown_limit=Decimal(args.drawdown_limit),
        max_position_size=Quantity(Decimal("1.0")),
    )

    print("Running cost-adjusted replay...")
    _tmp_db = Path(os.environ.get("TEMP", tempfile.gettempdir())) / f"bt5_{uuid.uuid4().hex[:8]}.sqlite"
    try:
        runner = BacktestRunner(
            fills=LEGACY_BT1_FILLS,
            db_path=_tmp_db,
            instrument=xauusd,
            risk_params=risk_params,
            initial_balance=initial_balance,
            strategy=adapter,
            bars=h1_bars,
            contract_size=contract_size,
            cost_per_trade=cost_per_trade,
        )
        result = runner.run()
    finally:
        import contextlib
        with contextlib.suppress(NameError):
            del runner  # type: ignore[name-defined]
        with contextlib.suppress(Exception):
            _tmp_db.unlink(missing_ok=True)

    total_cost = cost_per_trade * result.trade_count
    print("\n" + result.summary())
    print(f"\n--- Cost breakdown ---")
    print(f"  cost_per_trade  : ${cost_per_trade:.2f}")
    print(f"  trade_count     : {result.trade_count}")
    print(f"  total_cost      : ${total_cost:.2f}")

    curve = result.equity_curve()
    if curve and len(curve) >= 5:
        step = max(1, len(curve) // 8)
        print("\n--- Equity Curve " + "-" * 40)
        for i in range(0, len(curve), step):
            dt, eq = curve[i]
            ret = (eq - initial_balance.amount) / initial_balance.amount * 100
            print(f"  {dt.strftime('%Y-%m-%d')}  ${eq:>10,.2f}  ({float(ret):+.1f}%)")
        dt, eq = curve[-1]
        ret = (eq - initial_balance.amount) / initial_balance.amount * 100
        print(f"  {dt.strftime('%Y-%m-%d')}  ${eq:>10,.2f}  ({float(ret):+.1f}%)  <- final")

    tc = result.trade_count
    pf = float(result.profit_factor) if result.profit_factor != float("inf") else float("inf")
    dd = float(result.max_drawdown_pct)

    print("\n--- BT-5 Verdict (post-cost) " + "-" * 23)
    print(f"  Trade Count   : {tc}")
    print(f"  Profit Factor : {pf:.3f}" if pf != float("inf") else "  Profit Factor : Inf")
    print(f"  Max Drawdown  : {dd:.1f}%")
    print(f"  Win Rate      : {float(result.win_rate):.1%}")
    print(f"  Total Cost    : ${float(total_cost):.2f}")
    if tc < 5:
        verdict = "INSUFFICIENT DATA"
    elif pf < 1.0:
        verdict = "REJECTED after costs (PF < 1.0)"
    elif pf < 1.5 or dd > 10.0:
        verdict = "DEGRADED — review cost model"
    elif pf >= 1.5 and dd <= 10.0:
        verdict = "FOUNDER DEMO PILOT READY"
    print(f"  Verdict       : {verdict}")
    print("-" * 56)


if __name__ == "__main__":
    main()
