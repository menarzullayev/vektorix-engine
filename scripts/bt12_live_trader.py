"""BT-12 Live Demo Trader — H1 5-Strategy Portfolio

Approved configuration (BT-12 Phase E):
  Strategy:   H1 5-strategy portfolio (BT-9 E3 GOLD)
  Lot:        0.50 per strategy
  Account:    MetaQuotes-Demo #<MT5_ACCOUNT> ($5,000 demo)
  Max pos:    5 simultaneous (one per strategy, margin permitting)
  Instrument: XAUUSD only
  Duration:   24 hours or until stopped

Strategy magic numbers:
  1001 — ATR/EMA 1.1     (EMA 14/18/24, expansion=1.1)
  1002 — Keltner 2.5     (EMA 20, ATR 10, mult=2.5)
  1003 — MomROC 10/50    (ROC fast=10, slow=50, thr=0.5/0.2)
  1004 — Chandelier 22/3 (period=22, mult=3.0)
  1005 — ATR/EMA 1.05fast(EMA 7/10/14, expansion=1.05)

Status written to /tmp/bt12_live_status.json every 5 minutes.
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ─── Config ───────────────────────────────────────────────────────────────────

SYMBOL        = "XAUUSD"
LOT           = 0.50         # per strategy (BT-12 approved)
WARMUP        = 400          # H1 bars for indicator warmup
DURATION_H    = 24           # hours to run
POLL_SECS     = 30           # main loop poll interval
STATUS_INTERVAL= 300         # write status every 5 minutes
STATUS_FILE   = Path("/tmp/bt12_live_status.json")
LOG_FILE      = Path("/tmp/bt12_live_trades.log")
DEVIATION     = 50           # max price deviation (points)

# Strategy identifiers
MAGIC = {
    "atr_ema_1_1":   1001,
    "keltner_2_5":   1002,
    "mom_roc":       1003,
    "chandelier":    1004,
    "atr_ema_fast":  1005,
}

# SL/TP multipliers (in ATR units)
ATR_SL_MULT = 2.0
ATR_TP_MULT = 4.0

# Session filter for ATR/EMA strategies (UTC hours)
SESSION_START = 7
SESSION_END   = 16

# MT5 credentials
LOGIN    = int(os.environ.get("MT5_LOGIN",    "<MT5_ACCOUNT>"))
PASSWORD =     os.environ.get("MT5_PASSWORD", "O-AhJlH5")
SERVER   =     os.environ.get("MT5_SERVER",   "MetaQuotes-Demo")

# ─── Indicators ───────────────────────────────────────────────────────────────

def _ema(prices: list, period: int) -> float:
    """Last EMA value."""
    k = 2.0 / (period + 1)
    v = prices[0]
    for p in prices[1:]:
        v = v + k * (p - v)
    return v


def _ema_series(prices: list, period: int) -> list:
    k = 2.0 / (period + 1)
    out = [prices[0]]
    for p in prices[1:]:
        out.append(out[-1] + k * (p - out[-1]))
    return out


def _wilder_atr(highs: list, lows: list, closes: list, period: int) -> float:
    """Last ATR value using Wilder smoothing."""
    n = len(closes)
    trs = [highs[0] - lows[0]]
    for i in range(1, n):
        tr = max(highs[i] - lows[i],
                 abs(highs[i] - closes[i-1]),
                 abs(lows[i]  - closes[i-1]))
        trs.append(tr)
    atr = sum(trs[:period]) / period
    for i in range(period, n):
        atr = (atr * (period - 1) + trs[i]) / period
    return atr


def _atr_series(highs: list, lows: list, closes: list, period: int) -> list:
    n = len(closes)
    trs = [highs[0] - lows[0]]
    for i in range(1, n):
        tr = max(highs[i] - lows[i],
                 abs(highs[i] - closes[i-1]),
                 abs(lows[i]  - closes[i-1]))
        trs.append(tr)
    atr = sum(trs[:period]) / period
    out = [atr]
    for i in range(period, n):
        atr = (atr * (period - 1) + trs[i]) / period
        out.append(atr)
    return out


# ─── Signal checkers ──────────────────────────────────────────────────────────

def signal_atr_ema(highs, lows, closes, bar_hour: int,
                   ema_fast: int, ema_mid: int, ema_slow: int,
                   expansion: float, atr_period: int = 14, atr_avg: int = 20) -> str | None:
    """ATR/EMA expansion signal. Returns 'BUY', 'SELL', or None."""
    if bar_hour < SESSION_START or bar_hour >= SESSION_END:
        return None
    if len(closes) < max(ema_slow, atr_period, atr_avg) + 5:
        return None

    e_f = _ema(closes, ema_fast)
    e_m = _ema(closes, ema_mid)
    e_s = _ema(closes, ema_slow)

    atr_now = _wilder_atr(highs, lows, closes, atr_period)

    # ATR average (simple EMA of ATR values)
    atr_vals = _atr_series(highs, lows, closes, atr_period)
    if len(atr_vals) < atr_avg:
        return None
    atr_avg_val = sum(atr_vals[-atr_avg:]) / atr_avg

    expanding = atr_now > atr_avg_val * expansion
    if not expanding:
        return None

    if e_f > e_m > e_s:
        return "BUY"
    elif e_f < e_m < e_s:
        return "SELL"
    return None


def signal_keltner(highs, lows, closes,
                   ema_period: int = 20, atr_period: int = 10, mult: float = 2.5) -> str | None:
    """Keltner breakout signal."""
    if len(closes) < max(ema_period, atr_period) + 5:
        return None

    mid   = _ema(closes, ema_period)
    atr   = _wilder_atr(highs, lows, closes, atr_period)
    upper = mid + mult * atr
    lower = mid - mult * atr
    close = closes[-1]

    if close > upper:
        return "BUY"
    elif close < lower:
        return "SELL"
    return None


def signal_mom_roc(closes,
                   fast: int = 10, slow: int = 50,
                   fast_thr: float = 0.5, slow_thr: float = 0.2) -> str | None:
    """Momentum ROC signal."""
    if len(closes) < slow + 5:
        return None

    roc_f = (closes[-1] - closes[-fast-1]) / closes[-fast-1] * 100.0
    roc_s = (closes[-1] - closes[-slow-1]) / closes[-slow-1] * 100.0

    if roc_f > fast_thr and roc_s > slow_thr:
        return "BUY"
    elif roc_f < -fast_thr and roc_s < -slow_thr:
        return "SELL"
    return None


def signal_chandelier(highs, lows, closes,
                      period: int = 22, mult: float = 3.0) -> str | None:
    """Chandelier Exit direction signal (enter on direction alignment)."""
    if len(closes) < period + 10:
        return None

    atr = _wilder_atr(highs, lows, closes, period)
    highest_high = max(highs[-period:])
    lowest_low   = min(lows[-period:])

    chan_long  = highest_high - mult * atr   # long stop (below price in uptrend)
    chan_short = lowest_low   + mult * atr   # short stop (above price in downtrend)

    close = closes[-1]
    # In uptrend: price > chan_long  → bullish zone
    # In downtrend: price < chan_short → bearish zone
    if close > chan_long and close > chan_short:
        return "BUY"
    elif close < chan_short and close < chan_long:
        return "SELL"
    return None


# ─── ATR for SL/TP ────────────────────────────────────────────────────────────

def atr_for_sl(highs, lows, closes, period: int = 14) -> float:
    return _wilder_atr(highs, lows, closes, period)


# ─── Order management ─────────────────────────────────────────────────────────

def open_positions_by_magic(magic: int):
    import MetaTrader5 as mt5
    all_pos = mt5.positions_get(symbol=SYMBOL)
    if all_pos is None:
        return []
    return [p for p in all_pos if p.magic == magic]


def get_all_positions():
    import MetaTrader5 as mt5
    return mt5.positions_get(symbol=SYMBOL) or []


def place_order(direction: str, lot: float, sl_price: float, tp_price: float,
                magic: int, comment: str) -> dict:
    import MetaTrader5 as mt5

    tick = mt5.symbol_info_tick(SYMBOL)
    if tick is None:
        return {"success": False, "error": "no tick"}

    info = mt5.symbol_info(SYMBOL)
    if info is None:
        return {"success": False, "error": "no symbol info"}

    digits    = info.digits
    sl_price  = round(sl_price, digits)
    tp_price  = round(tp_price, digits)

    if direction == "BUY":
        price      = tick.ask
        order_type = mt5.ORDER_TYPE_BUY
    else:
        price      = tick.bid
        order_type = mt5.ORDER_TYPE_SELL

    price = round(price, digits)

    # Try IOC first, fallback to RETURN
    for filling in [mt5.ORDER_FILLING_IOC, mt5.ORDER_FILLING_RETURN, mt5.ORDER_FILLING_FOK]:
        request = {
            "action":      mt5.TRADE_ACTION_DEAL,
            "symbol":      SYMBOL,
            "volume":      lot,
            "type":        order_type,
            "price":       price,
            "sl":          sl_price,
            "tp":          tp_price,
            "deviation":   DEVIATION,
            "magic":       magic,
            "comment":     comment,
            "type_time":   mt5.ORDER_TIME_GTC,
            "type_filling":filling,
        }
        result = mt5.order_send(request)
        if result and result.retcode == mt5.TRADE_RETCODE_DONE:
            return {
                "success": True,
                "order":   result.order,
                "price":   result.price,
                "volume":  result.volume,
                "sl":      sl_price,
                "tp":      tp_price,
            }

    # All fill types failed
    result = mt5.order_send(request)
    return {
        "success": False,
        "retcode": result.retcode if result else -1,
        "error":   mt5.last_error(),
    }


def check_margin(lot: float) -> bool:
    """Return True if account has sufficient free margin for this trade."""
    import MetaTrader5 as mt5
    acct = mt5.account_info()
    if acct is None:
        return False

    tick = mt5.symbol_info_tick(SYMBOL)
    info = mt5.symbol_info(SYMBOL)
    if not tick or not info:
        return False

    notional        = lot * info.trade_contract_size * tick.ask
    required_margin = notional / acct.leverage if acct.leverage else notional
    buffer_margin   = required_margin * 1.3   # 30% safety buffer

    return acct.margin_free >= buffer_margin


# ─── Account state ────────────────────────────────────────────────────────────

def get_account_state():
    import MetaTrader5 as mt5
    acct     = mt5.account_info()
    if acct is None:
        return None
    positions = get_all_positions()
    pos_list  = []
    for p in positions:
        pos_list.append({
            "ticket":     p.ticket,
            "magic":      p.magic,
            "type":       "BUY" if p.type == 0 else "SELL",
            "volume":     p.volume,
            "price_open": round(p.price_open, 2),
            "price_now":  round(p.price_current, 2),
            "sl":         round(p.sl, 2),
            "tp":         round(p.tp, 2),
            "profit":     round(p.profit, 2),
            "comment":    p.comment,
            "time_open":  datetime.fromtimestamp(p.time, UTC).strftime("%Y-%m-%d %H:%M UTC"),
        })

    strategy_names = {v: k for k, v in MAGIC.items()}
    for p in pos_list:
        p["strategy"] = strategy_names.get(p["magic"], f"magic_{p['magic']}")

    return {
        "timestamp":   datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "balance":     round(acct.balance, 2),
        "equity":      round(acct.equity, 2),
        "margin_used": round(acct.margin, 2),
        "margin_free": round(acct.margin_free, 2),
        "unrealized":  round(acct.profit, 2),
        "positions":   pos_list,
        "n_positions": len(pos_list),
    }


def write_status(state: dict, extra: dict = None):
    data = {**state, **(extra or {})}
    STATUS_FILE.write_text(json.dumps(data, indent=2))


def print_status(state: dict):
    pos = state["positions"]
    print(f"\n{'='*70}")
    print(f"  BT-12 LIVE STATUS  —  {state['timestamp']}")
    print(f"{'='*70}")
    print(f"  Balance:     ${state['balance']:,.2f}")
    print(f"  Equity:      ${state['equity']:,.2f}")
    print(f"  Unrealized:  ${state['unrealized']:+.2f}")
    print(f"  Margin used: ${state['margin_used']:,.2f}  |  Free: ${state['margin_free']:,.2f}")
    print(f"  Realized PnL (session): ${state.get('realized_pnl', 0):+.2f}")
    print(f"  Open positions: {state['n_positions']}")
    if pos:
        print(f"\n  {'Strategy':<22} {'Side':4} {'Lot':5} {'Open':>10} {'Now':>10} {'SL':>10} {'TP':>10} {'P&L':>10}")
        print(f"  {'─'*22} {'─'*4} {'─'*5} {'─'*10} {'─'*10} {'─'*10} {'─'*10} {'─'*10}")
        for p in pos:
            print(f"  {p['strategy']:<22} {p['type']:4} {p['volume']:>5.2f} "
                  f"${p['price_open']:>9.2f} ${p['price_now']:>9.2f} "
                  f"${p['sl']:>9.2f} ${p['tp']:>9.2f} ${p['profit']:>+9.2f}")
    else:
        print(f"  (no open positions)")
    total_unrealized = sum(p["profit"] for p in pos)
    n_winning = sum(1 for p in pos if p["profit"] > 0)
    n_losing  = sum(1 for p in pos if p["profit"] < 0)
    exposure  = sum(p["volume"] for p in pos)
    print(f"\n  Unrealized: ${total_unrealized:+.2f}  "
          f"Winning: {n_winning}  Losing: {n_losing}  "
          f"Exposure: {exposure:.2f} lots ({exposure*100:.0f} oz)")
    print(f"{'='*70}")
    sys.stdout.flush()


def log_trade(msg: str):
    ts  = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    line = f"[{ts}] {msg}\n"
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line)
    print(line.strip())
    sys.stdout.flush()


# ─── Main check-and-trade loop ────────────────────────────────────────────────

def run_signal_check(mt5, last_bar_ts: int | None) -> int:
    """
    Fetch latest H1 bars, run signal logic, place orders if conditions met.
    Returns: new last_bar_ts
    """
    bars = mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_H1, 0, WARMUP + 10)
    if bars is None or len(bars) < 100:
        return last_bar_ts

    # bars[-1] = forming bar (not complete); bars[-2] = last closed bar
    closed_idx   = -2
    bar_ts       = int(bars[closed_idx]["time"])
    bar_time_utc = datetime.fromtimestamp(bar_ts, UTC)
    bar_hour     = bar_time_utc.hour

    if bar_ts == last_bar_ts:
        return last_bar_ts  # same bar, no new signal

    highs  = [float(b["high"])  for b in bars[:closed_idx+1]]
    lows   = [float(b["low"])   for b in bars[:closed_idx+1]]
    closes = [float(b["close"]) for b in bars[:closed_idx+1]]

    atr14 = _wilder_atr(highs, lows, closes, 14)

    log_trade(f"NEW H1 BAR: {bar_time_utc.strftime('%Y-%m-%d %H:00 UTC')} | "
              f"close=${closes[-1]:.2f} ATR=${atr14:.2f}")

    strategy_signals = [
        ("ATR_EMA_1.1",    MAGIC["atr_ema_1_1"],
         signal_atr_ema(highs, lows, closes, bar_hour, 14, 18, 24, 1.1)),
        ("KELTNER_2.5",    MAGIC["keltner_2_5"],
         signal_keltner(highs, lows, closes)),
        ("MOM_ROC_10_50",  MAGIC["mom_roc"],
         signal_mom_roc(closes)),
        ("CHANDELIER_22_3",MAGIC["chandelier"],
         signal_chandelier(highs, lows, closes)),
        ("ATR_EMA_FAST",   MAGIC["atr_ema_fast"],
         signal_atr_ema(highs, lows, closes, bar_hour, 7, 10, 14, 1.05)),
    ]

    for name, magic, sig in strategy_signals:
        if sig is None:
            continue

        # Check if already in a position for this strategy
        existing = open_positions_by_magic(magic)
        if existing:
            log_trade(f"  {name}: signal={sig} but already in position (ticket={existing[0].ticket})")
            continue

        # Check margin
        if not check_margin(LOT):
            log_trade(f"  {name}: signal={sig} — SKIPPED (insufficient margin)")
            continue

        # Calculate SL/TP
        sl_dist = ATR_SL_MULT * atr14
        tp_dist = ATR_TP_MULT * atr14

        tick = mt5.symbol_info_tick(SYMBOL)
        if tick is None:
            continue

        if sig == "BUY":
            entry  = tick.ask
            sl     = entry - sl_dist
            tp     = entry + tp_dist
        else:
            entry  = tick.bid
            sl     = entry + sl_dist
            tp     = entry - tp_dist

        comment = f"BT12-{name[:10]}"
        result  = place_order(sig, LOT, sl, tp, magic, comment)

        if result["success"]:
            log_trade(f"  ✓ {name}: OPENED {sig} {LOT} lot @ ${result['price']:.2f} "
                      f"SL=${sl:.2f} TP=${tp:.2f} order={result['order']}")
        else:
            log_trade(f"  ✗ {name}: FAILED {sig} — retcode={result.get('retcode')} "
                      f"error={result.get('error')}")

    return bar_ts


# ─── Realized PnL tracker ─────────────────────────────────────────────────────

def get_realized_pnl(mt5, start_ts: float) -> float:
    """Sum closed trades since session start."""
    start_dt = datetime.fromtimestamp(start_ts, UTC)
    history  = mt5.history_deals_get(start_dt, datetime.now(UTC))
    if history is None:
        return 0.0
    total = 0.0
    for d in history:
        if d.symbol == SYMBOL and d.magic in MAGIC.values():
            total += d.profit
    return round(total, 2)


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    import MetaTrader5 as mt5

    if not mt5.initialize():
        print(f"[FATAL] MT5 init failed: {mt5.last_error()}")
        sys.exit(1)

    time.sleep(1)
    mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_H1, 0, 10)
    time.sleep(1)

    if not mt5.login(LOGIN, PASSWORD, SERVER):
        print(f"[FATAL] Login failed: {mt5.last_error()}")
        mt5.shutdown(); sys.exit(1)

    acct = mt5.account_info()
    print(f"\n[MT5] Connected: #{acct.login}  balance=${acct.balance:.2f}  "
          f"leverage=1:{acct.leverage}  server={acct.server}")
    print(f"[BT12] Live trader starting | lot={LOT}/strategy | duration={DURATION_H}h")
    print(f"[BT12] Approved strategies: {list(MAGIC.keys())}")
    print(f"[BT12] Status file: {STATUS_FILE}")
    print(f"[BT12] Trade log:   {LOG_FILE}")

    log_trade(f"=== BT-12 LIVE TRADER STARTED === balance=${acct.balance:.2f} equity=${acct.equity:.2f}")

    start_time       = time.time()
    last_bar_ts      = None
    last_status_time = 0.0
    extra_state      = {"session_start": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC"),
                        "approved_lot":  LOT,
                        "strategies":    list(MAGIC.keys()),
                        "realized_pnl":  0.0}

    while time.time() - start_time < DURATION_H * 3600:
        try:
            # Run signal check
            last_bar_ts = run_signal_check(mt5, last_bar_ts)

            # Status report every 5 minutes
            now = time.time()
            if now - last_status_time >= STATUS_INTERVAL:
                state = get_account_state()
                if state:
                    state["realized_pnl"] = get_realized_pnl(mt5, start_time)
                    print_status(state)
                    write_status(state, extra_state)
                last_status_time = now

        except Exception as e:
            log_trade(f"[ERROR] {e}")

        time.sleep(POLL_SECS)

    # Final state
    log_trade("=== BT-12 LIVE TRADER ENDING (24h elapsed) ===")
    state = get_account_state()
    if state:
        state["realized_pnl"] = get_realized_pnl(mt5, start_time)
        print_status(state)
        write_status(state, {**extra_state, "ended": True})

    mt5.shutdown()
    print("[MT5] Terminal released. Session complete.")


if __name__ == "__main__":
    main()
