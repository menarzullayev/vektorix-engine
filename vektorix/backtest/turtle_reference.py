"""Engine-neutral reference for Turtle / Donchian 20/10 (STRATEGY_SPECIFICATIONS section 1, variant V1).

PARITY TOOL, NOT A BACKTEST. It replays ticks once and writes the decision log both engines (Nautilus, MT5) must
reproduce: every closed bar with its indicator values and signals, every order decision with its reason, every
fill. No performance figure is computed or returned; the private balance exists only because the position size
depends on it (SS-04). Costs (SS-50, ``vektorix.backtest.costs``) are bookkeeping in that private ledger: the
default is no cost at all, and the cost arithmetic of every closed position is logged in ``Log.costs``.

Rules (decision numbers refer to the specification):
* bars from BID ticks, identified by open time, closed by the first tick of a later interval (SS-01, SS-02);
  the caller supplies ``bar_ts`` on the clock whose grid is wanted (UTC for H4, NY-close clock for D1);
* Donchian channels exclude the current bar; ATR is Wilder's RMA seeded with a simple mean (SS-08);
* signals on the closed bar ``t`` (strict inequalities, SS-12), acted on at the first tick of ``t+1``;
* order inside that tick (SS-11): protective stop, then strategy exit, then entry;
* SS-43: a signal formed while a position is open is ignored, even if the protective stop closes that position on
  the very tick on which the signal would be acted upon (nothing is logged for it). The only exception is the
  strategy's own reversal: when the closed bar gives both the channel exit of the open position and the opposite
  entry signal, the exit and the entry are one decision and both run on that tick (exit first);
* long: opens at ask, closes at bid, stop compared with bid; short: the mirror image;
* stop = fill -/+ round(2 * ATR), ATR frozen at the signal bar (SS-13); no take-profit;
* size = 1% of the realised private balance over the stop distance, floored to the lot step (SS-04, SS-05);
* the data policy (``blocked``, SS-35) refuses a new entry right after the gap check, with ``SKIPPED_BLOCKED:P1..P3``;
* entry is skipped, with a reason, when: warm-up is not complete (SS-07), the tick follows a blocking data gap
  (SS-03, SS-35), the stop distance is not positive (SS-34), the stop is already in the market on the entry tick
  (SS-49: long ``bid <= stop``, short ``ask >= stop``; logged as ``SKIPPED_BEYOND_LEVEL`` with the stop level and
  0 steps), the size is below the minimum lot (SS-05), or the private free margin is not enough (SS-37);
* an open position is closed on the last tick (SS-33).

Arithmetic contract (so that three implementations can agree exactly): prices are integers in points; ATR is a
float in points; ``round_half_up(x) = floor(x + 0.5)``; lots are counted in whole lot steps as
``floor(risk * balance / (distance_points * value_of_one_point_per_step) + 1e-9)``.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON

ENTRY_LEN, EXIT_LEN, ATR_LEN, SL_ATR = 20, 10, 20, 2.0
WARM_UP_BARS = 5 * ATR_LEN  # SS-07: max(window lengths, 5 x longest recursive period)


@dataclass(frozen=True)
class Spec:
    digits: int
    contract_size: float  # units of the base asset in one lot
    lot_step: float = 0.01
    lot_min: float = 0.01
    lot_max: float = 200.0
    leverage: float = 100.0
    start_balance: float = 10_000.0
    risk: float = 0.01


@dataclass
class Log:
    bars: list[tuple[int, int, int, int, int, int, int, int, int, float, str]] = field(default_factory=list)
    events: list[tuple[int, int, str, str, int, int, int, str]] = field(default_factory=list)
    # bars:   open_ms, O, H, L, C, DH20, DL20, DH10, DL10, ATR (points), signal ("", "L", "S", "XL", "XS" joined by "+")
    # events: tick index, ts_ms, kind (ENTRY | EXIT | SKIP), side (L | S), price, stop, lot steps, reason
    costs: list[tuple[int, int, int, int, float, float]] = field(default_factory=list)
    # costs, one row per closed position: exit tick index, entry slip (points), exit slip (points), swap weight,
    # swap usd, commission usd (SS-50)


def round_half_up(x: float) -> int:
    return math.floor(x + 0.5)


def run(bar_ts: np.ndarray, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame_ms: int, spec: Spec, trade_from: int = 0,
        in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
        blocked: np.ndarray | None = None) -> Log:
    """Replay. ``bar_ts`` is the clock for bar boundaries, ``ts_ms`` the UTC time (logs, gap check).

    ``trade_from`` is the first tick index on which an entry may be sent: earlier ticks only build bars (warm-up
    months). ``in_gap(ts_prev_ms, ts_ms)`` is the data-policy gap test; ``None`` means no gaps. ``costs`` is the
    cost model of the private ledger (``None`` = ``costs.ZERO``): every execution is BOOKED at ``exec_price`` of its
    raw price, everything else (logged prices, levels, size, margin) keeps using the raw price. ``blocked`` is the
    per-tick data-policy array (``None`` = P0, 0 allowed, 1/2/3 refused with ``SKIPPED_BLOCKED:P<n>``): it concerns
    only a new entry, is read right after the gap check, and a refused signal is dropped (SS-35). The exit part of a
    reversal is an exit and still runs.
    """
    cm = ZERO if costs is None else costs
    log = Log()
    scale = 10**spec.digits
    step_value = spec.contract_size * spec.lot_step / scale  # account currency per point for one lot step
    highs: list[int] = []
    lows: list[int] = []
    closes: list[int] = []
    atr = math.nan
    tr_sum = 0.0
    balance = spec.start_balance
    pos = 0  # +1 long, -1 short, 0 flat
    entry_px = stop = steps = 0
    entry_booked = open_ms_utc = 0  # ledger price and UTC time of the entry tick
    cur: list[int] | None = None  # open_ms, o, h, l, c
    last = len(ts_ms) - 1

    def close_position(i: int, price: int, spread: int, reason: str) -> None:
        nonlocal pos, balance
        exit_booked = cm.exec_price(price, pos < 0, spread)
        weight = cm.swap_weight(open_ms_utc, int(ts_ms[i]))
        swap = cm.swap_usd(pos, weight, steps, step_value)
        commission = cm.commission_usd(steps, spec.lot_step)
        balance += pos * (exit_booked - entry_booked) * steps * step_value + swap - commission
        log.costs.append((i, abs(entry_booked - entry_px), abs(exit_booked - price), weight, swap, commission))
        log.events.append((i, int(ts_ms[i]), "EXIT", "L" if pos > 0 else "S", price, stop, steps, reason))
        pos = 0

    for i in range(len(ts_ms)):
        b, a, t = int(bid[i]), int(ask[i]), int(bar_ts[i])
        open_ms = t // frame_ms * frame_ms
        want_close = want_open = 0
        frozen_atr = math.nan
        new_bar = cur is None or cur[0] != open_ms
        if new_bar and cur is not None:  # bar `cur` has just closed: evaluate it (SS-11 step 1)
            _, o, h, lo, c = cur
            n = len(closes)
            if n >= 1:
                tr = max(h - lo, abs(h - closes[-1]), abs(lo - closes[-1]))
                if n < ATR_LEN:
                    tr_sum += tr
                elif n == ATR_LEN:
                    tr_sum += tr
                    atr = tr_sum / ATR_LEN
                else:
                    atr = (atr * (ATR_LEN - 1) + tr) / ATR_LEN
            sig = []
            dhe = dle = dhx = dlx = 0
            if n >= ENTRY_LEN:
                dhe, dle = max(highs[-ENTRY_LEN:]), min(lows[-ENTRY_LEN:])
                dhx, dlx = max(highs[-EXIT_LEN:]), min(lows[-EXIT_LEN:])
                if n >= WARM_UP_BARS:  # bars closed BEFORE this one; this bar is number n + 1
                    if c > dhe:
                        want_open = 1
                        sig.append("L")
                    elif c < dle:
                        want_open = -1
                        sig.append("S")
                    if pos > 0 and c < dlx:
                        want_close = 1
                        sig.append("XL")
                    elif pos < 0 and c > dhx:
                        want_close = 1
                        sig.append("XS")
            frozen_atr = atr
            if want_open and pos != 0 and not want_close:  # SS-43: signal formed with a position open, no reversal
                want_open = 0
            log.bars.append((cur[0], o, h, lo, c, dhe, dle, dhx, dlx, atr, "+".join(sig)))
            highs.append(h)
            lows.append(lo)
            closes.append(c)
        if new_bar:
            cur = [open_ms, b, b, b, b]
        else:
            assert cur is not None
            cur[2], cur[3], cur[4] = max(cur[2], b), min(cur[3], b), b

        # SS-11 step 2: protective stop, with this tick
        if pos > 0 and b <= stop:
            close_position(i, b, a - b, "SL")
        elif pos < 0 and a >= stop:
            close_position(i, a, a - b, "SL")
        # SS-11 step 3: strategy exit, then entry
        if want_close and pos != 0:
            close_position(i, b if pos > 0 else a, a - b, "CHANNEL")
        if want_open and pos == 0:
            side = "L" if want_open > 0 else "S"
            fill = a if want_open > 0 else b
            distance = round_half_up(SL_ATR * frozen_atr) if not math.isnan(frozen_atr) else 0
            sl = fill - distance if want_open > 0 else fill + distance
            skip_stop = 0
            reason = ""
            if i < trade_from:
                reason = "WARMUP_DATA"
            elif i == last:
                reason = "LAST_TICK"
            elif in_gap is not None and i > 0 and in_gap(int(ts_ms[i - 1]), int(ts_ms[i])):
                reason = "SKIPPED_BLOCKED:gap"
            elif blocked is not None and int(blocked[i]) != 0:  # data policy (SS-35): the signal is dropped
                reason = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(blocked[i])]
            elif distance <= 0:
                reason = "SKIPPED_BEYOND_LEVEL"
            elif (b <= sl) if want_open > 0 else (a >= sl):  # SS-49: the stop is already in the market on the entry tick
                reason = "SKIPPED_BEYOND_LEVEL"
                skip_stop = sl
            if reason:
                log.events.append((i, int(ts_ms[i]), "SKIP", side, fill, skip_stop, 0, reason))
            else:
                n_steps = math.floor(spec.risk * balance / (distance * step_value) + 1e-9)
                n_steps = min(n_steps, round_half_up(spec.lot_max / spec.lot_step))
                margin = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                if n_steps < round_half_up(spec.lot_min / spec.lot_step):
                    log.events.append((i, int(ts_ms[i]), "SKIP", side, fill, sl, n_steps, "SKIPPED_SIZE"))
                elif margin > balance:
                    log.events.append((i, int(ts_ms[i]), "SKIP", side, fill, sl, n_steps, "SKIPPED_MARGIN"))
                else:
                    pos, entry_px, stop, steps = want_open, fill, sl, n_steps
                    entry_booked, open_ms_utc = cm.exec_price(fill, want_open > 0, a - b), int(ts_ms[i])
                    log.events.append((i, int(ts_ms[i]), "ENTRY", side, fill, sl, n_steps, "SIGNAL"))
        if i == last and pos != 0:  # SS-33
            close_position(i, b if pos > 0 else a, a - b, "END_OF_TEST")
    return log
