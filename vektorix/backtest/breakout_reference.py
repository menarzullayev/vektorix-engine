"""Engine-neutral reference for Breakout Targets + ATR SL / 3 TP module (STRATEGY_SPECIFICATIONS section 3).

PARITY TOOL, NOT A BACKTEST. It replays ticks once and writes the decision log both engines (Nautilus, MT5) must
reproduce: every closed bar with its indicator values, pivots, box state and signals, every order decision with its
reason, every fill. No performance figure is computed or returned; the private balance exists only because the
position size depends on it (SS-04). Costs (SS-50, ``vektorix.backtest.costs``) are bookkeeping inputs of that
private balance: ``costs=None`` means no costs at all.

Variants (section 7.2, SS-21, SS-23): timeframe {H1, M15} is the ``frame_ms`` argument; the exit target
{TP1, TP2, TP3} is ``Variant.exit_target``. Six independent runs. Nothing else is tunable.

Rules (decision numbers refer to the specification):
* bars from BID ticks, identified by open time, closed by the first tick of a later interval, no bar for an
  interval without ticks (SS-01, SS-02); the bar index ``t`` is the 0-based count of closed bars;
* body_t = |C_t - O_t|; v1 = WMA(body, 99); v2 = EMA(body, 99), seeded with the simple mean of the first 99 bodies;
  crossunder_t = v1_t < v2_t and v1_{t-1} >= v2_{t-1};
* pivot high at bar p = t - 49: H_p is STRICTLY greater than every other high of bars p-49 .. p+49 (SS-24: ties on
  either side mean no pivot); it is confirmed at t = p + 49; pivot low is the mirror image. The last confirmed
  pivots are kept; ATR(14) is Wilder's RMA seeded with a simple mean (SS-08);
* box (BT:75-106): on crossunder with both pivots known, the pivot with the larger index starts the box (equal
  indices: the low branch). High nearer: top = its level, bot = min(L[start+1..t]); low nearer: bot = its level,
  top = max(H[start+1..t]). A box is created when bot <= C_t <= top and start > wede (overlap = false).
  ``wede`` is the right edge of the newest box as it was at the start of this bar (unchanged when no box exists);
  a box right edge is extended to t on every bar on which it survives (SS-24: semantics follow the code reading);
* every box is tested on the bar of its creation too: C_t > top -> LONG, C_t < bot -> SHORT, the box is removed,
  otherwise it is extended (BT:123-229). Boxes are tested oldest to newest, a later box overwrites the signal;
* a request (signal acted on) exists only when the signal is LONG/SHORT, no position was open when the bar closed
  (pseudocode: the test is made in on_bar_close, before the protective check of the same tick), warm-up is complete
  (bar index t >= 5 * 99 = 495, SS-07) and ATR is defined;
* order of events inside one tick (SS-11, section 7.5 correction 1): bar close -> protective levels -> entry;
* the request is executed on the first tick of bar t+1 only (long at ask, short at bid) and then dropped;
* SL = L_t - round_half_up(5 * ATR_t) for a long, H_t + round_half_up(5 * ATR_t) for a short (SS-22), ATR frozen at
  the signal bar; R = |fill - SL|; TP_i = fill +/- round_half_up(m_i * R), m = 0.5 / 1.0 / 1.5 (SS-22, SS-10:
  integer points, the distance is rounded, so long and short are symmetrical); only the TP of the variant is
  used, there is no partial close and no break-even (SS-23);
* long: stop compared with bid, closed at the tick bid; short: compared with ask, closed at the tick ask. A take
  profit is filled AT ITS LEVEL, also when the quote jumped over it (SS-38); a stop at the triggering tick's price;
* size = 1% of the realised private balance over R, floored to the lot step (SS-04, SS-05);
* entry is skipped, with a reason, in this order: ``WARMUP_DATA`` (tick before ``trade_from``), ``LAST_TICK``
  (the entry tick is the last tick), ``SKIPPED_BLOCKED:gap`` (SS-03, SS-35), ``SKIPPED_BLOCKED:P1..P3`` (the data
  policy ``blocked``, SS-35, read right after the gap check; the request is dropped, the take-profit variant plays no
  part), ``SKIPPED_BEYOND_LEVEL`` (SS-34: fill
  is not on the right side of the SL, or the TP is already reached by the other side of the quote) and, since SS-49,
  the stop is already in the market on the entry tick (long: bid <= SL, short: ask >= SL), ``SKIPPED_SIZE`` (below the minimum lot, SS-05), ``SKIPPED_MARGIN`` (private free margin, SS-37). No reason string
  is new compared with the Turtle reference;
* an open position is closed on the last tick, ``END_OF_TEST`` (SS-33). Margin stop-out (SS-37) is not modelled,
  like in the Turtle reference.

Costs (SS-50): every execution is BOOKED at ``costs.exec_price(raw, buy, ask - bid of the tick it happens on)``;
the logged price, the levels, the stop distance used for sizing and the margin check keep the RAW price. Closing a
position does ``balance += side * (exit_booked - entry_booked) * steps * step_value + swap - commission`` (in this
order) and appends one row to ``Log.costs``: (exit tick index, entry slip points, exit slip points, swap weight,
swap_usd, commission_usd).

Arithmetic contract (so that three implementations can agree exactly): prices are integers in points;
``round_half_up(x) = floor(x + 0.5)``; lots are counted in whole lot steps as
``floor(risk * balance / (R_points * value_of_one_point_per_step) + 1e-9)``. Floating-point values and their
order of operations (all plain IEEE doubles, evaluated left to right, no fused multiply-add):

* TR_t = max(H-L, |H-C_prev|, |L-C_prev|) (integers), exists from the second bar;
* ATR: after 14 TRs ``atr = tr_sum / 14.0``; then ``atr = (atr * 13 + tr) / 14``;
* WMA: ``v1 = num / 4950.0`` where ``num = sum_{i=0..98} (99 - i) * body_{t-i}`` is an exact integer;
* EMA: at the 99th body ``ema = sum_of_99_bodies / 99.0`` (exact integer sum), then
  ``ema = (0.02 * body) + ((1.0 - 0.02) * ema)`` where the constant is ``alpha = 2.0 / 100.0``; the two products are
  rounded to double before the addition;
* 5 * ATR: ``5.0 * atr`` then ``round_half_up``; TP distance: ``m * R`` (m a double, R an integer) then
  ``round_half_up``; the sizing formula as above.

Log layout. ``Log.bars`` (one tuple per closed bar, field names in ``BAR_COLUMNS``):
open_ms, O, H, L, C, atr, v1, v2, crossunder (0/1), piv_hi_idx, piv_hi_lvl, piv_lo_idx, piv_lo_lvl, wede,
n_boxes, box_start, box_top, box_bot, signal, request. Undefined floats are NaN, undefined integers are -1.
``n_boxes`` and the newest-box fields describe the boxes at evaluation time (after a possible creation, before the
breakout test removes one). ``signal`` is the raw breakout ("L", "S" or ""); ``request`` is the signal after the
position / warm-up / ATR gate. ``wede`` is the value used in this bar's creation test.
``Log.events``: (tick index, ts_ms, kind, side, price, stop, lot steps, reason, tp). ``tp`` is the take-profit level
of the variant, 0 when it is not defined (a skip whose R is not positive). Kinds: ENTRY (reason SIGNAL), EXIT
(reason TP, SL or END_OF_TEST), SKIP. This strategy has no PENDING, CANCEL or MODIFY events.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON

RANGE_LEN = 99  # `len`: WMA / EMA period of the body
PIVOT_LEN = 49  # `len_` = int(99 / 2): pivot half-window
ATR_LEN = 14
SL_ATR = 5.0
TP_MULT = (0.5, 1.0, 1.5)  # TP1, TP2, TP3
WARM_UP_BARS = 5 * RANGE_LEN  # SS-07: max(windows, 5 x longest recursive period), 495
WMA_DEN = RANGE_LEN * (RANGE_LEN + 1) / 2.0  # 4950.0
EMA_ALPHA = 2.0 / (RANGE_LEN + 1)

BAR_COLUMNS = (
    "open_ms", "o", "h", "l", "c", "atr", "v1", "v2", "cross", "piv_hi_idx", "piv_hi_lvl", "piv_lo_idx", "piv_lo_lvl",
    "wede", "n_boxes", "box_start", "box_top", "box_bot", "signal", "request",
)

BarRow = tuple[int, int, int, int, int, float, float, float, int, int, int, int, int, int, int, int, int, int, str, str]
EventRow = tuple[int, int, str, str, int, int, int, str, int]
CostRow = tuple[int, int, int, int, float, float]  # exit tick, entry slip, exit slip, swap weight, swap_usd, commission_usd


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


@dataclass(frozen=True)
class Variant:
    """The only strategy parameter: which take profit closes the whole position (SS-23)."""

    exit_target: int  # 1 = TP1 (0.5 R), 2 = TP2 (1.0 R), 3 = TP3 (1.5 R)

    def __post_init__(self) -> None:
        if self.exit_target not in (1, 2, 3):
            raise ValueError(f"exit_target must be 1, 2 or 3, got {self.exit_target!r}")


@dataclass
class Log:
    bars: list[BarRow] = field(default_factory=list)
    events: list[EventRow] = field(default_factory=list)
    costs: list[CostRow] = field(default_factory=list)


def round_half_up(x: float) -> int:
    return math.floor(x + 0.5)


def run(bar_ts: np.ndarray, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame_ms: int, spec: Spec, variant: Variant,
        trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
        blocked: np.ndarray | None = None) -> Log:
    """Replay. ``bar_ts`` is the clock for bar boundaries, ``ts_ms`` the UTC time (logs, gap check).

    ``trade_from`` is the first tick index on which an entry may be sent: earlier ticks only build bars (warm-up
    months). ``in_gap(ts_prev_ms, ts_ms)`` is the data-policy gap test; ``None`` means no gaps. ``costs`` is the
    cost model of the private ledger (SS-50); ``None`` behaves like ``costs.ZERO``. ``blocked`` is the per-tick
    data-policy array (``None`` = P0, 0 allowed, 1/2/3 refused with ``SKIPPED_BLOCKED:P<n>``): it concerns only a new
    entry, is read right after the gap check, and a refused request is dropped (SS-35). Exits are never affected.
    """
    cost = ZERO if costs is None else costs
    log = Log()
    scale = 10**spec.digits
    step_value = spec.contract_size * spec.lot_step / scale  # account currency per point for one lot step
    tp_mult = TP_MULT[variant.exit_target - 1]
    highs: list[int] = []
    lows: list[int] = []
    closes: list[int] = []
    bodies: list[int] = []
    atr = math.nan
    tr_sum = 0.0
    ema = math.nan
    v1_prev = v2_prev = math.nan
    piv_hi_idx = piv_hi_lvl = piv_lo_idx = piv_lo_lvl = -1
    boxes: list[list[int]] = []  # newest first; each box is [start, top, bot, right]
    wede = 0
    balance = spec.start_balance
    pos = 0  # +1 long, -1 short, 0 flat
    entry_px = stop = tp = steps = 0
    entry_booked = entry_i = 0  # ledger price of the entry and the tick index it happened on
    cur: list[int] | None = None  # open_ms, o, h, l, c
    last = len(ts_ms) - 1
    req_side = req_sl = 0  # request formed at the last bar close: +1 / -1 and the stop level

    def close_position(i: int, price: int, reason: str) -> None:
        nonlocal pos, balance
        exit_booked = cost.exec_price(price, pos < 0, int(ask[i]) - int(bid[i]))  # a short exit buys
        weight = cost.swap_weight(int(ts_ms[entry_i]), int(ts_ms[i]))
        swap = cost.swap_usd(pos, weight, steps, step_value)
        commission = cost.commission_usd(steps, spec.lot_step)
        balance += pos * (exit_booked - entry_booked) * steps * step_value + swap - commission
        log.events.append((i, int(ts_ms[i]), "EXIT", "L" if pos > 0 else "S", price, stop, steps, reason, tp))
        log.costs.append((i, abs(entry_booked - entry_px), abs(exit_booked - price), weight, swap, commission))
        pos = 0

    for i in range(len(ts_ms)):
        b, a, t_clock = int(bid[i]), int(ask[i]), int(bar_ts[i])
        open_ms = t_clock // frame_ms * frame_ms
        req_side = req_sl = 0  # a request lives for the first tick of the next bar only
        new_bar = cur is None or cur[0] != open_ms
        if new_bar and cur is not None:  # bar `cur` has just closed: evaluate it (SS-11 step 1)
            _, o, h, lo, c = cur
            n = len(closes)  # bars closed before this one
            if n >= 1:
                tr = max(h - lo, abs(h - closes[-1]), abs(lo - closes[-1]))
                if n < ATR_LEN:
                    tr_sum += tr
                elif n == ATR_LEN:
                    tr_sum += tr
                    atr = tr_sum / ATR_LEN
                else:
                    atr = (atr * (ATR_LEN - 1) + tr) / ATR_LEN
            highs.append(h)
            lows.append(lo)
            closes.append(c)
            bodies.append(abs(c - o))
            t = n  # index of the bar that has just closed
            nb = n + 1
            v1 = v2 = math.nan
            if nb >= RANGE_LEN:
                num = 0
                for k in range(RANGE_LEN):
                    num += (RANGE_LEN - k) * bodies[nb - 1 - k]
                v1 = num / WMA_DEN
                if nb == RANGE_LEN:
                    ema = sum(bodies) / RANGE_LEN
                else:
                    ema = EMA_ALPHA * bodies[nb - 1] + (1.0 - EMA_ALPHA) * ema
                v2 = ema
            cross = nb > RANGE_LEN and v1 < v2 and v1_prev >= v2_prev
            v1_prev, v2_prev = v1, v2
            if t >= 2 * PIVOT_LEN:  # pivot window [t-98 .. t] is complete; the candidate is t-49
                p, first = t - PIVOT_LEN, t - 2 * PIVOT_LEN
                if highs[p] > max(highs[first:p]) and highs[p] > max(highs[p + 1:t + 1]):
                    piv_hi_idx, piv_hi_lvl = p, highs[p]
                if lows[p] < min(lows[first:p]) and lows[p] < min(lows[p + 1:t + 1]):
                    piv_lo_idx, piv_lo_lvl = p, lows[p]
            if boxes:
                wede = boxes[0][3]  # the right edge written on the previous bar
            if cross and piv_hi_idx >= 0 and piv_lo_idx >= 0:
                if piv_hi_idx > piv_lo_idx:
                    start, top, bot = piv_hi_idx, piv_hi_lvl, min(lows[piv_hi_idx + 1:t + 1])
                else:
                    start, bot, top = piv_lo_idx, piv_lo_lvl, max(highs[piv_lo_idx + 1:t + 1])
                if bot <= c <= top and start > wede:
                    boxes.insert(0, [start, top, bot, t])
            n_boxes = len(boxes)
            snap = (boxes[0][0], boxes[0][1], boxes[0][2]) if boxes else (-1, -1, -1)
            sig = 0
            kept: list[list[int]] = []
            for box in reversed(boxes):  # oldest to newest
                if c > box[1]:
                    sig = 1
                elif c < box[2]:
                    sig = -1
                else:
                    box[3] = t
                    kept.append(box)
            boxes = kept[::-1]
            request = ""
            if sig and pos == 0 and t >= WARM_UP_BARS and not math.isnan(atr):
                distance = round_half_up(SL_ATR * atr)
                req_side = sig
                req_sl = lo - distance if sig > 0 else h + distance
                request = "L" if sig > 0 else "S"
            log.bars.append((cur[0], o, h, lo, c, atr, v1, v2, int(cross), piv_hi_idx, piv_hi_lvl, piv_lo_idx, piv_lo_lvl, wede,
                             n_boxes, snap[0], snap[1], snap[2], "" if not sig else ("L" if sig > 0 else "S"), request))
        if new_bar:
            cur = [open_ms, b, b, b, b]
        else:
            assert cur is not None
            cur[2], cur[3], cur[4] = max(cur[2], b), min(cur[3], b), b

        # SS-11 step 2: protective levels, with this tick; SL first (the two can never hold together)
        if pos > 0:
            if b <= stop:
                close_position(i, b, "SL")
            elif b >= tp:
                close_position(i, tp, "TP")  # SS-38: at the level, not at the tick price
        elif pos < 0:
            if a >= stop:
                close_position(i, a, "SL")
            elif a <= tp:
                close_position(i, tp, "TP")
        # SS-11 step 3: entry at the first tick of the bar after the signal
        if req_side and pos == 0:
            side = "L" if req_side > 0 else "S"
            fill = a if req_side > 0 else b
            risk_points = fill - req_sl if req_side > 0 else req_sl - fill
            level = 0
            if risk_points > 0:
                reach = round_half_up(tp_mult * risk_points)
                level = fill + reach if req_side > 0 else fill - reach
            beyond = risk_points <= 0 or (b >= level if req_side > 0 else a <= level)
            beyond = beyond or (b <= req_sl if req_side > 0 else a >= req_sl)  # SS-49: the stop is already in the market
            reason = ""
            if i < trade_from:
                reason = "WARMUP_DATA"
            elif i == last:
                reason = "LAST_TICK"
            elif in_gap is not None and i > 0 and in_gap(int(ts_ms[i - 1]), int(ts_ms[i])):
                reason = "SKIPPED_BLOCKED:gap"
            elif blocked is not None and int(blocked[i]) != 0:  # data policy (SS-35): the request is dropped
                reason = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(blocked[i])]
            elif beyond:
                reason = "SKIPPED_BEYOND_LEVEL"
            if reason:
                log.events.append((i, int(ts_ms[i]), "SKIP", side, fill, req_sl, 0, reason, level))
            else:
                n_steps = math.floor(spec.risk * balance / (risk_points * step_value) + 1e-9)
                n_steps = min(n_steps, round_half_up(spec.lot_max / spec.lot_step))
                margin = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                if n_steps < round_half_up(spec.lot_min / spec.lot_step):
                    log.events.append((i, int(ts_ms[i]), "SKIP", side, fill, req_sl, n_steps, "SKIPPED_SIZE", level))
                elif margin > balance:
                    log.events.append((i, int(ts_ms[i]), "SKIP", side, fill, req_sl, n_steps, "SKIPPED_MARGIN", level))
                else:
                    pos, entry_px, stop, tp, steps = req_side, fill, req_sl, level, n_steps
                    entry_booked, entry_i = cost.exec_price(fill, req_side > 0, a - b), i
                    log.events.append((i, int(ts_ms[i]), "ENTRY", side, fill, req_sl, n_steps, "SIGNAL", level))
        if i == last and pos != 0:  # SS-33
            close_position(i, b if pos > 0 else a, "END_OF_TEST")
    return log
