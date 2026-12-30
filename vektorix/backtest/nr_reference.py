"""Engine-neutral reference for NR2/NR20 + Inside Bar (Smart NR), corrected t+1 variant
(STRATEGY_SPECIFICATIONS section 4; decisions SS-25..SS-32, D-029, SS-33..SS-38, SS-41).

PARITY TOOL, NOT A BACKTEST. It replays ticks once and writes the decision log that the other engines (Nautilus, MT5)
must reproduce: every closed bar with the values the setup depends on, every virtual order created or cancelled,
every fill. Costs (SS-50) only touch the private ledger, never an order, level or log price; no performance figure is
computed or returned; the private balance exists only because the position size depends on it (SS-04).

Registered variants (section 7.2): timeframe {H1, M15} (the ``frame_ms`` argument) x pending-order expiry
{20 closed bars, unlimited} x stop mode {hard intrabar stop, close-based stop} (the ``Variant``). Nothing else is tunable.

Rules (decision numbers refer to the specification):
* bars from BID ticks, identified by open time, closed by the first tick of a later interval (SS-01, SS-02); no bar for
  an interval without ticks. Bars are numbered 0, 1, 2 ... in the order they open ("bar ordinal").
* r(n,t) = max(H over bars t-n+1..t) - min(L over the same bars), n = 2..20 (the current bar is INCLUDED, 4.4);
  NR(n,t) = r(n,t) < min(r(n,t-1) .. r(n,t-20)) (strict); rk(n,t) = number of k in t-19..t with r(n,k-1) <= r(n,k)
  (the specification's (1/L) factor is dropped: the integer count orders the candidates identically);
  candidates C_t = {n : NR(n,t)}; n* = argmin rk, ties to the smaller n (SS-25). Inside Bar is OFF (SS-28), so n*=1 never
  happens. setupNow_t = C_t is not empty; newSetup_t = setupNow_t and not setupNow_(t-1).
* a NEW setup creates the pending box Hi = max(H over t-n*+1..t), Lo = min(L over the same bars), left = t-n*+1, and
  REPLACES the pending box that was alive (CANCEL ``REPLACED``). A setup that merely continues changes nothing.
* trend filter (SS-26), frozen at the setup bar: allow_long = C_t > EMA200_t, allow_short = C_t < EMA200_t (strict;
  EMA_0 = C_0, EMA_t = alpha*C_t + (1-alpha)*EMA_(t-1), alpha = 2/201, evaluated as ``alpha * c + one_minus_alpha * ema``
  with ``alpha = 2.0 / 201.0`` and ``one_minus_alpha = 1.0 - alpha`` computed once, plain IEEE doubles).
* virtual stop orders (SS-32, SS-41): long fires on the first tick with ask >= Hi, short on the first tick with bid <= Lo,
  only if that side is allowed, only while no position is open; the fill is the tick's ask (long) / bid (short); when both
  sides fire on one tick the long side wins. The tick that creates the pending box (the first tick of bar t+1) is
  already checked. After a trigger the box is consumed whatever the outcome (entry or skip).
* expiry (SS-27, SS-36): counted in CLOSED bars; with expiry 20 the box is checked on the ticks of bars t+1..t+20 and
  cancelled (``EXPIRED``) at the close of bar t+20, i.e. on the first tick of bar t+21; with expiry ``None`` never.
* a blocking data gap (``in_gap``) between the previous tick and this tick cancels the pending box (``SKIPPED_BLOCKED:gap``),
  a box that was alive before the gap and a box created on the gap tick alike (SS-36, SS-35). An open position
  is not touched by a gap.
* data policy (SS-39, ``blocked``): a trigger on a tick with ``blocked[i] != 0`` is NOT executed and, unlike every other skip, does
  NOT consume the box: it stays pending (its lifetime counter, the replacement by a newer setup and the gap cancel work as
  before) and one ``SKIP`` event ``SKIPPED_BLOCKED:P<code>`` is logged per BOX AND CODE (the first refused trigger tick with that code; later
  refused ticks of the same box and code are silent, a different code logs once more, a new box starts clean). The check sits after
  ``WARMUP_DATA`` / ``LAST_TICK`` (those still consume the box) and before ``SKIPPED_OVERLAP``; a gap cancels the box first.
  ``blocked=None`` is policy P0 (today's behaviour). It never touches bars, exits or an open position.
* order inside one tick (SS-11 + section 7.5 correction 1): (0) gap cancel of an old box; (1) a bar closes: its row is
  logged, the box is created / replaced / expired, the close-based stop condition is evaluated; (2) protective levels of an
  open position with this tick (emergency / hard stop, then take-profit); (3) strategy exit (close-based stop);
  (4) gap cancel of a new box, then the virtual stop orders. An exit and an opposite entry on one tick: exit first.
* TP (SS-29, SS-38): tgt = Hi + 2*rng (long) / Lo - 2*rng (short), rng = max(Hi - Lo, tick), levels from the BOX, not from
  the fill; filled AT ITS LEVEL. Long TP: bid >= tgt, short TP: ask <= tgt.
* stop, mode "hard" (SS-29a): long bid <= Lo, short ask >= Hi, filled at the triggering tick's price. Mode "close"
  (SS-29b, D-029): the position is closed on the first tick after a bar whose close C <= Lo (short: C >= Hi), at that
  tick's bid (ask); it is evaluated on every bar that closes while the position is open, including the bar in which the
  entry happened; in addition an emergency hard stop long Hi - 2*rng / short Lo + 2*rng (tick level: bid <= / ask >=,
  filled at the tick price). Size is computed from the distance fill -> hard stop (a) or fill -> emergency stop (b), 4.9.
* overlap (SS-30): a trigger is dropped (``SKIPPED_OVERLAP``) when left <= bar ordinal of the last ENTRY + 50.
* size = 1% of the realised private balance over the stop distance, floored to the lot step (SS-04, SS-05);
  entry is skipped, with a reason, when: the tick is before ``trade_from`` (``WARMUP_DATA``), it is the last tick
  (``LAST_TICK``), the overlap rule blocks it, the fill is at or beyond the stop level or at or beyond the TP level
  (``SKIPPED_BEYOND_LEVEL``, SS-34), or the stop ORDER that would be placed with the entry is already in the market on the
  entry tick (SS-49: long ``bid <= stop``, short ``ask >= stop``, the stop being the hard stop in mode "hard" and the emergency
  stop in mode "close"; same reason ``SKIPPED_BEYOND_LEVEL``), the size is below the minimum lot (``SKIPPED_SIZE``) or the private free margin is not
  enough (``SKIPPED_MARGIN``, SS-37). The test of these reasons runs in this order.
* warm-up (SS-07, 7.5 correction 4): no setup is evaluated before ``WARM_UP_BARS`` = 1000 bars have closed (the first bar
  that may carry a setup is bar ordinal 1000); EMA and the r series are updated from the first bar on.
* an open position is closed on the last tick (SS-33, ``END_OF_TEST``). The stop-out of SS-37 is not modelled (as in the Turtle
  reference).

Reason strings. SKIP: WARMUP_DATA, LAST_TICK, SKIPPED_BLOCKED:P1..P3 (box stays pending), SKIPPED_OVERLAP (new), SKIPPED_BEYOND_LEVEL, SKIPPED_SIZE, SKIPPED_MARGIN.
CANCEL: REPLACED (new), EXPIRED (new), SKIPPED_BLOCKED:gap. ENTRY: TRIGGER. EXIT: SL (hard stop), SL_EMERGENCY, SL_CLOSE,
TP, END_OF_TEST. PENDING: ``NR<n*>``.

Arithmetic contract: prices are integers in points; EMA is a float; ``round_half_up(x) = floor(x + 0.5)``; lots are
counted in whole lot steps as ``floor(risk * balance / (distance_points * value_of_one_point_per_step) + 1e-9)``.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON

LOOK_BACK = 20  # lookBack L (NR:52)
N_MIN, N_MAX = 2, 20  # n range (NR:228)
EMA_LEN = 200
EXIT_R = 2  # exitR: TP distance in boxes (NR:80)
EMERGENCY_BOXES = 2  # D-029: emergency stop at 2 boxes from the entry edge
OVERLAP_BLOCK_BARS = 50  # SS-30
WARM_UP_BARS = 1000  # SS-07 / section 7.5 correction 4 (tests may shrink it with monkeypatch; it is not a run argument)
EXPIRY_BARS = 20  # SS-27

Bar = tuple[int, int, int, int, int, float, int, int, int, int, int, str]
Event = tuple[int, int, str, str, int, int, int, str, int, int, int, int]
CostRow = tuple[int, int, int, int, float, float]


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
    tick: int = 1  # minimum price increment in points (mintick of 4.8)


@dataclass(frozen=True)
class Variant:
    """One registered variant (the timeframe is the ``frame_ms`` argument of ``run``)."""

    expiry: int | None  # 20 closed bars, or None = unlimited (SS-27)
    close_stop: bool  # False: hard intrabar stop (SS-29a); True: close-based stop + emergency stop (SS-29b)

    def __post_init__(self) -> None:
        if self.expiry not in (EXPIRY_BARS, None):
            raise ValueError(f"expiry must be {EXPIRY_BARS} or None, got {self.expiry!r}")


VARIANTS: tuple[Variant, ...] = tuple(Variant(e, c) for e in (EXPIRY_BARS, None) for c in (False, True))


@dataclass
class Log:
    bars: list[Bar] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    costs: list[CostRow] = field(default_factory=list)
    # bars:   open_ms, O, H, L, C (bid), EMA200 (float), cand_mask (bit n set when NR(n); 0 before warm-up), n* (0 = none),
    #         rk(n*) (integer count), Hi, Lo (box of n*, 0 = none), signal: "" | "SETUP" | "NEW" (+ "AL" / "AS" on NEW)
    #         (+ "XL" / "XS" when the close-based stop condition of the open position holds), parts joined by "+"
    # events: tick index, ts_ms, kind (ENTRY | EXIT | SKIP | PENDING | CANCEL), side, price, stop, lot steps, reason,
    #         then the trailing fields tp, box_hi, box_lo, box_left (bar ordinal of the left edge).
    #   ENTRY / EXIT / SKIP: side L | S; price = fill; stop = the level the size was computed from (hard stop in mode "hard",
    #     emergency stop in mode "close"); tp = take-profit level; box = the box that triggered.
    #   PENDING: side = sides the frozen trend filter allows ("LS", "L", "S" or "-"), price = stop = steps = tp = 0,
    #     reason = "NR<n*>".
    #   CANCEL: side "-", price = stop = steps = tp = 0, box = the cancelled box.
    # costs:  one row per closed position: exit tick index, entry slip (points), exit slip (points), swap weight, swap USD,
    #         commission USD (SS-50; the slips are |booked - raw| price).


def round_half_up(x: float) -> int:
    return math.floor(x + 0.5)


@dataclass
class _Box:
    hi: int
    lo: int
    left: int
    born: int  # bar ordinal of the bar whose close created the box
    allow_long: bool
    allow_short: bool
    refused: int = 0  # bit c set: a trigger of this box was already refused with policy code c (logged once per box and code)


def run(bar_ts: np.ndarray, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame_ms: int, spec: Spec, variant: Variant,
        trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
        blocked: np.ndarray | None = None) -> Log:
    """Replay. ``bar_ts`` is the clock for bar boundaries, ``ts_ms`` the UTC time (logs, gap check).

    ``trade_from`` is the first tick index on which an entry may be sent: earlier ticks only build bars and boxes (warm-up
    months). ``in_gap(ts_prev_ms, ts_ms)`` is the data-policy gap test; ``None`` means no gaps.
    ``costs`` (SS-50) is booked in the private ledger only; ``None`` is ``costs.ZERO``.
    ``blocked`` is the per-tick policy array (0 allowed, 1..3 refused, SS-39); ``None`` is policy P0.
    """
    cm = ZERO if costs is None else costs
    log = Log()
    scale = 10**spec.digits
    step_value = spec.contract_size * spec.lot_step / scale  # account currency per point for one lot step
    alpha = 2.0 / (EMA_LEN + 1)
    one_minus_alpha = 1.0 - alpha
    highs: list[int] = []
    lows: list[int] = []
    closes: list[int] = []
    r_hist: list[list[int]] = [[] for _ in range(N_MAX + 1)]  # r_hist[n][bar ordinal]
    ema = math.nan
    setup_prev = False
    pend: _Box | None = None
    last_entry_bar: int | None = None
    balance = spec.start_balance
    pos = 0  # +1 long, -1 short, 0 flat
    entry_booked = entry_slip = entry_ms = 0  # ledger price of the entry, its slippage in points, UTC time of the entry tick
    stop = steps = tp = 0
    p_hi = p_lo = p_left = 0  # box of the open position
    cur: list[int] | None = None  # open_ms, o, h, l, c
    last = len(ts_ms) - 1
    want_close = False

    def emit(i: int, kind: str, side: str, price: int, stop_: int, steps_: int, reason: str, tp_: int, box: tuple[int, int, int]) -> None:
        log.events.append((i, int(ts_ms[i]), kind, side, price, stop_, steps_, reason, tp_, box[0], box[1], box[2]))

    def close_position(i: int, price: int, reason: str) -> None:
        nonlocal pos, balance
        booked = cm.exec_price(price, pos < 0, int(ask[i]) - int(bid[i]))
        weight = cm.swap_weight(entry_ms, int(ts_ms[i]))
        swap = cm.swap_usd(pos, weight, steps, step_value)
        commission = cm.commission_usd(steps, spec.lot_step)
        balance += pos * (booked - entry_booked) * steps * step_value + swap - commission
        log.costs.append((i, entry_slip, abs(booked - price), weight, swap, commission))
        emit(i, "EXIT", "L" if pos > 0 else "S", price, stop, steps, reason, tp, (p_hi, p_lo, p_left))
        pos = 0

    def cancel(i: int, reason: str) -> None:
        nonlocal pend
        assert pend is not None
        emit(i, "CANCEL", "-", 0, 0, 0, reason, 0, (pend.hi, pend.lo, pend.left))
        pend = None

    def gap_at(i: int) -> bool:
        return in_gap is not None and i > 0 and in_gap(int(ts_ms[i - 1]), int(ts_ms[i]))

    def close_bar(i: int, bar: list[int]) -> None:
        """Bar `bar` has just closed on tick i: log its row, create / replace / expire the box, evaluate the close stop."""
        nonlocal ema, setup_prev, pend, want_close
        _, o, h, lo, c = bar
        highs.append(h)
        lows.append(lo)
        closes.append(c)
        t = len(closes) - 1
        ema = float(c) if t == 0 else alpha * c + one_minus_alpha * ema
        run_hi, run_lo = h, lo
        for n in range(N_MIN, N_MAX + 1):  # r(n,t): window of the n newest bars (truncated at the start of the data)
            j = t - n + 1
            if j >= 0:
                run_hi, run_lo = max(run_hi, highs[j]), min(run_lo, lows[j])
            r_hist[n].append(run_hi - run_lo)
        sig: list[str] = []
        cand_mask = n_star = best_rk = box_hi = box_lo = 0
        if t >= WARM_UP_BARS:  # t bars closed before this one; this bar is number t + 1
            for n in range(N_MIN, N_MAX + 1):
                series = r_hist[n]
                if series[t] < min(series[t - LOOK_BACK:t]):
                    cand_mask |= 1 << n
                    rk = sum(1 for k in range(t - LOOK_BACK + 1, t + 1) if series[k - 1] <= series[k])
                    if n_star == 0 or rk < best_rk:  # strict: the smaller n wins a tie
                        n_star, best_rk = n, rk
            setup_now = n_star != 0
            is_new = setup_now and not setup_prev
            setup_prev = setup_now
            if n_star:
                box_hi, box_lo = max(highs[t - n_star + 1:t + 1]), min(lows[t - n_star + 1:t + 1])
            if is_new:
                if pend is not None:
                    cancel(i, "REPLACED")
                pend = _Box(box_hi, box_lo, t - n_star + 1, t, c > ema, c < ema)
                sides = ("L" if pend.allow_long else "") + ("S" if pend.allow_short else "")
                emit(i, "PENDING", sides or "-", 0, 0, 0, f"NR{n_star}", 0, (pend.hi, pend.lo, pend.left))
                sig += ["NEW"] + (["AL"] if pend.allow_long else []) + (["AS"] if pend.allow_short else [])
            elif setup_now:
                sig.append("SETUP")
            if pend is not None and variant.expiry is not None and t - pend.born >= variant.expiry:
                cancel(i, "EXPIRED")
        if pos != 0 and variant.close_stop:
            if pos > 0 and c <= p_lo:
                want_close = True
                sig.append("XL")
            elif pos < 0 and c >= p_hi:
                want_close = True
                sig.append("XS")
        log.bars.append((bar[0], o, h, lo, c, ema, cand_mask, n_star, best_rk, box_hi, box_lo, "+".join(sig)))

    for i in range(len(ts_ms)):
        b, a, t_clock = int(bid[i]), int(ask[i]), int(bar_ts[i])
        open_ms = t_clock // frame_ms * frame_ms
        want_close = False
        if pend is not None and gap_at(i):  # (0) a box that was alive before the gap
            cancel(i, "SKIPPED_BLOCKED:gap")
        new_bar = cur is None or cur[0] != open_ms
        if new_bar and cur is not None:  # (1) SS-11 step 1
            close_bar(i, cur)
        if new_bar:
            cur = [open_ms, b, b, b, b]
        else:
            assert cur is not None
            cur[2], cur[3], cur[4] = max(cur[2], b), min(cur[3], b), b

        # (2) protective levels of the open position, with this tick
        if pos > 0:
            if b <= stop:
                close_position(i, b, "SL_EMERGENCY" if variant.close_stop else "SL")
            elif b >= tp:
                close_position(i, tp, "TP")  # SS-38: at its level
        elif pos < 0:
            if a >= stop:
                close_position(i, a, "SL_EMERGENCY" if variant.close_stop else "SL")
            elif a <= tp:
                close_position(i, tp, "TP")
        # (3) strategy exit: the close-based stop
        if want_close and pos != 0:
            close_position(i, b if pos > 0 else a, "SL_CLOSE")
        # (4) virtual stop orders
        if pend is not None and gap_at(i):  # a box created on a gap tick
            cancel(i, "SKIPPED_BLOCKED:gap")
        if pend is not None and pos == 0:
            long_hit = pend.allow_long and a >= pend.hi
            short_hit = pend.allow_short and b <= pend.lo
            if long_hit or short_hit:
                box, pend = pend, None  # the trigger consumes the box whatever happens next
                is_long = long_hit
                side = "L" if is_long else "S"
                fill = a if is_long else b
                rng = max(box.hi - box.lo, spec.tick)
                tgt = box.hi + EXIT_R * rng if is_long else box.lo - EXIT_R * rng
                hard = box.lo if is_long else box.hi
                emergency = box.hi - EMERGENCY_BOXES * rng if is_long else box.lo + EMERGENCY_BOXES * rng
                sl = emergency if variant.close_stop else hard
                distance = fill - sl if is_long else sl - fill
                bx = (box.hi, box.lo, box.left)
                reason = ""
                quiet = False
                if i < trade_from:
                    reason = "WARMUP_DATA"
                elif i == last:
                    reason = "LAST_TICK"
                elif blocked is not None and int(blocked[i]) != 0:  # SS-39: refused, the box stays pending
                    code = int(blocked[i])
                    reason = f"SKIPPED_BLOCKED:{BLOCK_REASON[code]}"
                    pend = box
                    quiet = bool(box.refused >> code & 1)  # one SKIP row per box and code; later refusals are silent
                    box.refused |= 1 << code
                elif last_entry_bar is not None and box.left <= last_entry_bar + OVERLAP_BLOCK_BARS:
                    reason = "SKIPPED_OVERLAP"
                elif (b <= sl if is_long else a >= sl) or distance <= 0 or (fill >= tgt if is_long else fill <= tgt):  # SS-49, SS-34
                    reason = "SKIPPED_BEYOND_LEVEL"
                if reason:
                    if not quiet:
                        emit(i, "SKIP", side, fill, sl, 0, reason, tgt, bx)
                else:
                    n_steps = math.floor(spec.risk * balance / (distance * step_value) + 1e-9)
                    n_steps = min(n_steps, round_half_up(spec.lot_max / spec.lot_step))
                    margin = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                    if n_steps < round_half_up(spec.lot_min / spec.lot_step):
                        emit(i, "SKIP", side, fill, sl, n_steps, "SKIPPED_SIZE", tgt, bx)
                    elif margin > balance:
                        emit(i, "SKIP", side, fill, sl, n_steps, "SKIPPED_MARGIN", tgt, bx)
                    else:
                        pos, stop, steps, tp = (1 if is_long else -1), sl, n_steps, tgt
                        entry_booked = cm.exec_price(fill, is_long, a - b)
                        entry_slip, entry_ms = abs(entry_booked - fill), int(ts_ms[i])
                        p_hi, p_lo, p_left = bx
                        last_entry_bar = len(closes)  # ordinal of the bar that is open now
                        emit(i, "ENTRY", side, fill, sl, n_steps, "TRIGGER", tgt, bx)
        if i == last and pos != 0:  # SS-33
            close_position(i, b if pos > 0 else a, "END_OF_TEST")
    return log
