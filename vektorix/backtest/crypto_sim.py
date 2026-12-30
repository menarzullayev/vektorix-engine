"""1m event simulator for ONE crypto perpetual trade (entry -> SL / TP / time / trailing / liquidation exit).

Rules (CRYPTO_VOL_BREAKOUT_PREREG.md sections 4-5):
* entry: market at the OPEN of bar ``entry_i`` with slippage against the trade; SL/TP are checked on that same bar;
* SL and TP touched in the same 1m bar -> SL (conservative); a bar whose OPEN is already beyond the SL fills at the open;
* liquidation (isolated, ``CryptoCosts.liquidation_price``) wins over the SL only when it is nearer to the entry; the whole
  margin plus the liquidation fee is lost;
* every fill pays taker fee and slippage against the trade; TP is taker too;
* time exit: at the open of bar ``time_exit_i``; trailing: ``sl_updater`` sees the CLOSED bar ``j`` and its answer applies
  from bar ``j + 1``, and the stop only ever moves in the trade's favour;
* funding: ``funding_payment`` over ``(entry ts, exit ts]`` with the close of the 1m bar before each instant as mark.

Risk limits, position sizing decisions and walk-forward live in the shared modules; they plug in through :class:`RiskGate`
(``approve`` is called BEFORE ``simulate_trade``; this module never decides size).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from vektorix.backtest.crypto_costs import CryptoCosts, funding_payment

MINUTE_MS = 60_000


@dataclass(frozen=True)
class Bars:
    ts: np.ndarray  # int64 ms, bar OPEN time, strictly +1 minute
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray  # noqa: E741
    c: np.ndarray


@dataclass(frozen=True)
class Trade:
    side: int
    qty: float
    entry_i: int
    exit_i: int
    entry_px: float  # fill price incl. slippage
    exit_px: float
    reason: str  # sl | sl_gap | tp | time | liquidation | end_of_data
    gross: float
    fees: float
    slippage: float  # USDT cost already inside the fill prices, reported separately
    funding: float  # positive = paid
    pnl: float  # net, USDT


class RiskGate(Protocol):
    """Plug-in point of the shared risk module: return the approved quantity (0.0 = rejected) and a reason string."""

    def approve(
        self, symbol: str, ts_ms: int, side: int, price: float, stop_frac: float
    ) -> tuple[float, str]: ...


def simulate_trade(
    bars: Bars,
    entry_i: int,
    side: int,
    qty: float,
    sl: float,
    tp: float | None,
    costs: CryptoCosts,
    leverage: float,
    funding_ts_ms: list[int],
    funding_rate: list[float],
    time_exit_i: int | None = None,
    sl_updater: Callable[[int, float, float], float] | None = None,
) -> Trade:
    raw_entry = float(bars.o[entry_i])
    entry_px = costs.fill_price(side, raw_entry)
    liq = costs.liquidation_price(side, raw_entry, leverage)
    n = len(bars.ts)
    reason, exit_i, raw_exit = "end_of_data", n - 1, float(bars.c[n - 1])
    liq_hit = False
    for j in range(entry_i, n):
        if time_exit_i is not None and j >= time_exit_i and j > entry_i:
            reason, exit_i, raw_exit = "time", j, float(bars.o[j])
            break
        o, hi, lo = float(bars.o[j]), float(bars.h[j]), float(bars.l[j])
        adverse = lo if side > 0 else hi  # worst price of the bar for this side
        favour = hi if side > 0 else lo
        sl_hit = adverse <= sl if side > 0 else adverse >= sl
        liq_in = adverse <= liq if side > 0 else adverse >= liq
        tp_hit = tp is not None and (favour >= tp if side > 0 else favour <= tp)
        liq_first = liq_in and ((liq > sl) if side > 0 else (liq < sl))
        if liq_first or (liq_in and not sl_hit):
            reason, exit_i, raw_exit, liq_hit = "liquidation", j, liq, True
            break
        if sl_hit:
            gap = j > entry_i and ((o <= sl) if side > 0 else (o >= sl))
            reason, exit_i, raw_exit = ("sl_gap", j, o) if gap else ("sl", j, sl)
            break
        if tp_hit:
            reason, exit_i, raw_exit = "tp", j, float(tp)  # type: ignore[arg-type]
            break
        if sl_updater is not None:
            new_sl = sl_updater(j, float(bars.c[j]), sl)
            sl = max(sl, new_sl) if side > 0 else min(sl, new_sl)
    exit_px = raw_exit if liq_hit else costs.fill_price(-side, raw_exit)
    entry_ts = int(bars.ts[entry_i])
    # funding instants t with entry open < t <= exit time; an exit at a bar open still pays an instant at that open
    exit_ts = int(bars.ts[exit_i]) + (
        0 if reason in ("sl_gap", "time") else MINUTE_MS - 1
    )  # in-bar exit: before the next instant
    fts, frate = funding_ts_ms, funding_rate

    def mark_at(t: int) -> float:
        k = (
            int(np.searchsorted(bars.ts, t - MINUTE_MS, "right")) - 1
        )  # bar opened at t-1min, closed at t
        return float(bars.c[max(k, 0)])

    funding = funding_payment(side, qty, entry_ts, exit_ts, fts, frate, mark_at)
    slippage = qty * (raw_entry * costs.slip_bps / 1e4) + (
        0.0 if liq_hit else qty * raw_exit * costs.slip_bps / 1e4
    )
    entry_fee = costs.fee(qty, entry_px)
    if liq_hit:
        margin = qty * raw_entry / leverage
        liq_fee = qty * liq * costs.liq_fee
        gross = -margin
        fees = entry_fee + liq_fee
        # the margin already contains the losses; fees and funding beyond it are charged on top (isolated margin)
        pnl = gross - fees - funding
    else:
        gross = side * (exit_px - entry_px) * qty
        fees = entry_fee + costs.fee(qty, exit_px)
        pnl = gross - fees - funding
    return Trade(
        side, qty, entry_i, exit_i, entry_px, exit_px, reason, gross, fees, slippage, funding, pnl
    )
