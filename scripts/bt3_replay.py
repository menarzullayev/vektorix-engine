#!/usr/bin/env python3
"""BT-3: ICT Historical Replay - XAUUSD 2020->2025.

Requires: MT5 terminal running under Wine with historical data downloaded.

Usage (from repo root):
    python scripts/bt3_replay.py [--from 2020-01-01] [--to 2025-12-31] [--balance 5000]

The script:
  1. Connects to MT5 and fetches XAUUSD bars for all 7 ICT timeframes.
  2. Runs BacktestRunner with ICTScalperAdapter over H1 driver bars.
  3. Prints the full BT-3 report: trade count, win rate, profit factor,
     max drawdown, final equity, equity curve checkpoints, yearly returns.

Simplifications still in effect (BT-3 scope = BT-2 + real data):
  S1: entry price = bar.close (not signal.entry_price).
  S2: SL/TP not wired — all exits by reversal signal.
  S3: bar-close evaluation only, no tick-level tap detection.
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

# Wine/Windows Python defaults stdout to CP1252; force UTF-8 so Unicode in
# any output (section separators, special chars) doesn't crash.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ── repo root on path ─────────────────────────────────────────────────────────
try:
    _REPO: Path | None = Path(__file__).resolve().parents[1]
except IndexError:
    # Running from Wine root (e.g. C:\bt3_replay.py) — rely on PYTHONPATH
    _REPO = None

if _REPO is not None:
    if str(_REPO) not in sys.path:
        sys.path.insert(0, str(_REPO))
    _LEGACY_SRC = str(_REPO / "legacy-trade" / "src")
    if _LEGACY_SRC not in sys.path:
        sys.path.insert(0, _LEGACY_SRC)
else:
    # PYTHONPATH must include both repo root and legacy-trade/src
    _legacy_candidates = [p for p in sys.path if "legacy-trade" not in p]
    for _p in list(sys.path):
        _leg = str(Path(_p) / "legacy-trade" / "src")
        if Path(_leg).exists() and _leg not in sys.path:
            sys.path.insert(0, _leg)


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="BT-3 ICT Historical Replay")
    p.add_argument("--from", dest="start", default="2020-01-01",
                   help="Start date YYYY-MM-DD (default: 2020-01-01)")
    p.add_argument("--to", dest="end", default="2025-12-31",
                   help="End date YYYY-MM-DD (default: 2025-12-31)")
    p.add_argument("--balance", type=str, default="5000",
                   help="Initial balance in USD (default: 5000)")
    p.add_argument("--contract-size", type=str, default="100",
                   help="XAUUSD contract size in oz/lot (default: 100)")
    p.add_argument("--drawdown-limit", type=str, default="0.20",
                   help="Drawdown circuit threshold 0..1 (default: 0.20)")
    p.add_argument("--daily-loss-limit", type=str, default="500",
                   help="Daily loss limit USD (default: 500)")
    p.add_argument("--debug", action="store_true",
                   help="Print signal funnel breakdown after replay")
    p.add_argument("--driver-tf", default="H1", choices=["H1", "M15", "M5"],
                   help="Driver timeframe for bar-close evaluation (default: H1)")
    p.add_argument("--min-tier", default="silver",
                   choices=["bronze", "silver", "gold", "diamond"],
                   help="Minimum ICT signal tier (default: silver)")
    p.add_argument("--max-active-pois", type=int, default=100,
                   help="POI tracker capacity (default: 100; higher = more signals, slower)")
    return p.parse_args()


def main() -> None:
    args = _parse_args()

    try:
        import MetaTrader5 as mt5  # type: ignore[import-not-found]
    except ImportError:
        print("ERROR: MetaTrader5 not installed. Run under Wine with:")
        print("  pip install MetaTrader5")
        sys.exit(1)

    if not mt5.initialize():
        print(f"ERROR: MT5 initialize() failed: {mt5.last_error()}")
        sys.exit(1)

    import time
    time.sleep(1)  # terminal needs ~1s to warm up before history API is ready

    # Warm up M15 cache — MT5 terminal only keeps TF data for open charts.
    # A single copy_rates_from_pos call triggers background download so the
    # subsequent copy_rates_range in fetch_multi_tf returns real bars.
    _warm = mt5.copy_rates_from_pos("XAUUSD", 15, 0, 500)
    if _warm is not None and len(_warm) > 0:
        time.sleep(1)  # brief pause for background download to catch up

    from vektorix.backtest.data import Mt5HistoricalFetcher, fetch_multi_tf
    from vektorix.backtest.ict_adapter import ICTScalperAdapter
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
    end_dt = datetime.strptime(args.end, "%Y-%m-%d").replace(tzinfo=UTC)
    start_ts = Timestamp(start_dt)
    end_ts = Timestamp(end_dt)
    initial_balance = Money(Decimal(args.balance), _USD)
    contract_size = Decimal(args.contract_size)

    xauusd = Instrument("XAUUSD")
    sid = StrategyInstanceId("ict-bt3")

    print(f"\n{'='*52}")
    print("  BT-3 ICT Historical Replay - XAUUSD")
    print(f"  {args.start} -> {args.end}")
    print(f"  Initial: ${initial_balance.amount:,.2f}  contract_size: {contract_size}")
    print(f"{'='*52}\n")

    fetcher = Mt5HistoricalFetcher(mt5)

    print("Fetching historical data...")
    all_bars = fetch_multi_tf(fetcher, xauusd, start_ts, end_ts)

    if not all_bars:
        print("ERROR: No bars returned. Check MT5 connection and symbol history.")
        mt5.shutdown()
        sys.exit(1)

    for tf, bars in sorted(all_bars.items(), key=lambda x: x[0].value):
        print(f"  {tf.value:>4}: {len(bars):>6,} bars")

    # ICT warmup gate: M15 is mandatory for POI evaluation.
    m15_count = len(all_bars.get(Timeframe.M15, []))
    if m15_count < 50:
        print(f"ERROR: M15 has only {m15_count} bars (need >= 50 for ICT warmup).")
        print("  Open XAUUSD M15 chart in MT5 terminal, wait 30s, then retry.")
        mt5.shutdown()
        sys.exit(1)

    driver_tf = Timeframe(args.driver_tf)
    if driver_tf not in all_bars:
        print(f"ERROR: {args.driver_tf} bars not available.")
        mt5.shutdown()
        sys.exit(1)

    driver_bars = all_bars[driver_tf]
    print(f"\nDriver ({args.driver_tf}): {len(driver_bars):,} bars")
    print(f"Period    : {driver_bars[0].timestamp.value.date()} -> {driver_bars[-1].timestamp.value.date()}")

    mt5.shutdown()

    from scalp.strategy.signal import SignalTier  # type: ignore[import-untyped]
    _TIER_MAP = {
        "bronze": SignalTier.BRONZE,
        "silver": SignalTier.SILVER,
        "gold": SignalTier.GOLD,
        "diamond": SignalTier.DIAMOND,
    }
    min_tier = _TIER_MAP[args.min_tier]
    print(f"\nBuilding ICTScalperAdapter (min_tier={args.min_tier.upper()}, max_pois={args.max_active_pois})...")
    adapter = ICTScalperAdapter(
        xauusd, sid, all_bars,
        lot_size=Quantity(Decimal("0.01")),
        debug=args.debug,
        min_tier=min_tier,
        max_active_pois=args.max_active_pois,
    )

    risk_params = RiskParameters(
        total_exposure_cap=Money(initial_balance.amount * 2, _USD),
        margin_floor=Decimal("0"),
        daily_loss_limit=Money(Decimal(args.daily_loss_limit), _USD),
        drawdown_limit=Decimal(args.drawdown_limit),
        max_position_size=Quantity(Decimal("1.0")),
    )

    print("Running replay...")
    _tmp_db = Path(os.environ.get("TEMP", tempfile.gettempdir())) / f"bt3_{uuid.uuid4().hex[:8]}.sqlite"
    try:
        runner = BacktestRunner(
            fills=LEGACY_BT1_FILLS,
            db_path=_tmp_db,
            instrument=xauusd,
            risk_params=risk_params,
            initial_balance=initial_balance,
            strategy=adapter,
            bars=driver_bars,
            contract_size=contract_size,
        )
        result = runner.run()
    finally:
        import contextlib
        with contextlib.suppress(NameError):
            del runner  # type: ignore[name-defined]
        with contextlib.suppress(Exception):
            _tmp_db.unlink(missing_ok=True)

    print("\n" + result.summary())

    if args.debug:
        funnel = adapter.signal_funnel()
        total = funnel["bars_total"] or 1
        warm = funnel["bars_warm"] or 1
        print("\n--- Signal Funnel (debug) " + "-" * 27)
        print(f"  bars_total          : {funnel['bars_total']:>6,}")
        print(f"  bars_cold           : {funnel['bars_cold']:>6,}  ({funnel['bars_cold']/total*100:.1f}%  warmup gate)")
        print(f"  bars_warm           : {funnel['bars_warm']:>6,}  ({funnel['bars_warm']/total*100:.1f}%)")
        print(f"  warm_no_signal      : {funnel['bars_warm_no_signal']:>6,}  ({funnel['bars_warm_no_signal']/warm*100:.1f}%  of warm)")
        print(f"  warm_with_signal    : {funnel['bars_warm_with_signal']:>6,}  ({funnel['bars_warm_with_signal']/warm*100:.1f}%  of warm)")
        rejects = funnel["ict_reject_counts"]
        if rejects:
            print("  ICT reject breakdown:")
            for reason, count in sorted(rejects.items(), key=lambda x: -x[1]):
                print(f"    {reason:<40}: {count:>5,}")
        print("-" * 52)

    # Equity curve checkpoints (every 10% of trades)
    curve = result.equity_curve()
    if curve and len(curve) >= 10:
        step = max(1, len(curve) // 10)
        print("\n--- Equity Curve (10 checkpoints) " + "-" * 18)
        for i in range(0, len(curve), step):
            dt, eq = curve[i]
            ret = (eq - initial_balance.amount) / initial_balance.amount * 100
            print(f"  {dt.strftime('%Y-%m-%d')}  ${eq:>10,.2f}  ({float(ret):+.1f}%)")
        dt, eq = curve[-1]
        ret = (eq - initial_balance.amount) / initial_balance.amount * 100
        print(f"  {dt.strftime('%Y-%m-%d')}  ${eq:>10,.2f}  ({float(ret):+.1f}%)  <- final")


if __name__ == "__main__":
    main()
