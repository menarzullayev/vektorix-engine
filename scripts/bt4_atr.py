#!/usr/bin/env python3
"""BT-4 Phase 2: ATR/EMA State Machine M5 replay — XAUUSD 2020→2025.

Strategy: EMA14/18/24 alignment + ATR expansion spike → entry
SL = 2.0×ATR, TP = 3.0×ATR (RR 1:1.5), session 07:00-16:00 UTC.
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
    p = argparse.ArgumentParser(description="BT-4 ATR/EMA State Machine Replay")
    p.add_argument("--from", dest="start", default="2020-01-01")
    p.add_argument("--to",   dest="end",   default="2025-12-31")
    p.add_argument("--balance",        type=str, default="5000")
    p.add_argument("--contract-size",  type=str, default="100")
    p.add_argument("--drawdown-limit", type=str, default="0.20")
    p.add_argument("--daily-loss-limit", type=str, default="500")
    p.add_argument("--expansion-ratio", type=float, default=1.5)
    p.add_argument("--stop-atr-mult",   type=float, default=2.0)
    p.add_argument("--rr-ratio",        type=float, default=1.5)
    p.add_argument("--driver-tf", default="M5", choices=["M5", "M15", "H1"])
    return p.parse_args()


def main() -> None:
    args = _parse_args()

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

    # Warm up the driver TF cache
    _TF_CODE = {"M5": 5, "M15": 15, "H1": 16385}
    _warm = mt5.copy_rates_from_pos("XAUUSD", _TF_CODE[args.driver_tf], 0, 500)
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
    sid    = StrategyInstanceId("atr-ema-bt4")

    driver_tf = Timeframe(args.driver_tf)

    print(f"\n{'='*56}")
    print("  BT-4 Phase 2: ATR/EMA State Machine — XAUUSD")
    print(f"  {args.start} -> {args.end}  driver={args.driver_tf}")
    print(f"  Initial: ${initial_balance.amount:,.2f}  contract_size: {contract_size}")
    print(f"  Expansion={args.expansion_ratio}×  SL={args.stop_atr_mult}×ATR  TP={args.stop_atr_mult*args.rr_ratio:.1f}×ATR")
    print(f"{'='*56}\n")

    fetcher = Mt5HistoricalFetcher(mt5)

    print(f"Fetching {args.driver_tf} bars...")
    driver_bars = fetcher.fetch(xauusd, driver_tf, start_ts, end_ts)
    mt5.shutdown()

    if not driver_bars:
        print(f"ERROR: No {args.driver_tf} bars returned.")
        sys.exit(1)

    print(f"  {args.driver_tf}: {len(driver_bars):,} bars")
    print(f"  Period: {driver_bars[0].timestamp.value.date()} -> {driver_bars[-1].timestamp.value.date()}")

    print(f"\nBuilding ATREMAAdapter...")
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

    print("Running replay...")
    _tmp_db = Path(os.environ.get("TEMP", tempfile.gettempdir())) / f"bt4_{uuid.uuid4().hex[:8]}.sqlite"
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

    curve = result.equity_curve()
    if curve and len(curve) >= 5:
        step = max(1, len(curve) // 10)
        print("\n--- Equity Curve " + "-" * 35)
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

    print("\n--- BT-4 Phase 2 Verdict " + "-" * 27)
    print(f"  Trade Count   : {tc}")
    print(f"  Profit Factor : {pf:.3f}" if pf != float("inf") else "  Profit Factor : Inf")
    print(f"  Max Drawdown  : {dd:.1f}%")
    print(f"  Win Rate      : {float(result.win_rate):.1%}")
    if tc < 5:
        verdict = "INSUFFICIENT DATA"
    elif pf < 1.0:
        verdict = "REJECTED (PF < 1.0)"
    elif tc < 20 or pf < 1.20 or dd > 10.0:
        verdict = "CANDIDATE (below SUCCESS threshold)"
    elif pf >= 1.80 and dd <= 5.0 and tc >= 150:
        verdict = "PLATINUM LIGHT"
    elif pf >= 1.50 and dd <= 8.0 and tc >= 100:
        verdict = "GOLD LIGHT"
    elif pf >= 1.30 and dd <= 10.0 and tc >= 50:
        verdict = "GREEN LIGHT"
    else:
        verdict = "SUCCESS (TC>=20, PF>1.20, DD<10%)"
    print(f"  Verdict       : {verdict}")
    print("-" * 52)


if __name__ == "__main__":
    main()
