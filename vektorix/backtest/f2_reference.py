"""Engine-neutral reference for F2, the London-hour intraday momentum (F2_SPEC_DRAFT v0.5, implementation plan v0.2).

PARITY TOOL, NOT A BACKTEST. It replays ticks once and writes the decision log that the Nautilus and MT5 versions
must reproduce: one ``days`` row per table day, every order decision with its reason, every fill. No performance
figure is computed or returned; the private balance exists only because the position size depends on it (SS-04).
Costs (SS-50, ``costs.py``) live in that private ledger only: every execution is BOOKED at
``costs.exec_price(raw, buy, spread_of_the_tick)``; levels, sizing and the logged prices keep the RAW fill (N-01).

How it runs. The input is a tick series (``ts_ms`` non-decreasing, ``bid`` / ``ask`` integer points) and the day
table of ``f2_windows`` (one row per London trading day). The tick arrays are NEVER turned into Python lists: each
day is a handful of ``searchsorted`` look-ups, a min/max over a view of the window, and a block-wise scan (4M
ticks at a time) for the stop of the single open position, so 100 million ticks cost a few MB of temporaries.

Rules, per day ``(t0, t1, exit)`` (all instants are UTC ms):
* ``B(t)`` = bid of the LAST tick with ``ts <= t`` (several ticks on one instant: the last one in file order). It is
  STALE when that tick is older than ``late_ms`` (5 minutes, strictly older), or when there is no such tick;
* SIGNAL BID (v0.4, A-3): ``B(t)``, the window bids and ``M20`` come from the RAW (unstressed) bid, ``signal_bid``
  (``None`` = the ``bid`` array itself, which is the raw bid of every zero-stress cost view). Execution (the fill, the
  stop, the stop trigger, the exit price, slippage, the margin monitor, the entry skip checks) uses the ``bid`` / ``ask``
  arrays, i.e. the stressed quotes of the chosen cost view. So every cost view trades the same days;
* window bids = the ticks with ``t0 <= ts < t1``; ``window_min`` / ``window_max`` over them; ``range = max - min``;
* THIN WINDOW (v0.4, A-4): a day enters the history, and may give a signal, only when the window ticks fall on at least
  ``min_minutes`` (50) distinct UTC minutes (``ts // 60000``). Otherwise the day is ``NO_SIGNAL`` / ``THIN_WINDOW``
  (whatever the warm-up state), its range is NOT appended to the history and it does not count for the warm-up. Every
  other day (signal, no signal, gap, late ...) appends its range;
* ``r = B(t1) - B(t0)`` (points); ``r == 0`` is no trade; ``r > 0`` long, ``r < 0`` short;
* ``M20`` = median of the ranges of the previous ``m20_days`` (20) days of the table that have a range, the current
  day excluded. Ranges are integers; for an even count the median is the mean of the two middle values and is rounded
  with ``round_half_up`` to an integer point (TQ-3), computed in integers as ``(a + b + 1) // 2``. Fewer than 20 such
  days: warm-up, no signal (``decision NO_SIGNAL``, ``reason WARMUP_M20``), no event;
* signal: ``|r| >= k * M20``. ``k`` is the exact rational ``Fraction`` (1/2, 1, 3/2), and the test is done in
  integers as ``|r| * k.denominator >= k.numerator * M20``: no float is involved, so equality at the boundary is exact
  and identical in every implementation (``0.5 * M20`` would also be exact in a double, but 1.5 times an odd M20 is the
  kind of product that must not depend on the language);
* entry candidate: the first tick STRICTLY after ``t1`` (index ``e``); the tick on ``t1`` itself is part of ``B(t1)``.
  ENTRY at ``ask[e]`` (long) / ``bid[e]`` (short);
* stop distance ``D = M20`` points, ``stop = fill - D`` (long) / ``fill + D`` (short), from the raw fill;
* the stop is checked on the ticks AFTER the entry tick up to and including the time-exit tick (the entry tick itself
  never triggers it: the entry skip ``SKIPPED_BEYOND_LEVEL`` covers a stop already reached, SS-49): long when
  ``bid <= stop``, short when ``ask >= stop``; the exit is filled at THAT tick's price (SS-38; a gap through the stop
  fills beyond it) and has the reason ``SL`` (``SL_DATA_DEFECT`` when that tick is at or after the day's ``rollover_ms``, A-1). When the stop and the time exit fall on the same tick the protective
  block runs first (SS-11 order), so the reason is ``SL`` (the price is the same);
* time exit: the first tick with ``ts >= exit`` (20:45:00 UTC), long at bid, short at ask, reason ``TIME_EXIT``, or
  ``DATA_DEFECT`` when that tick is AT OR AFTER the day's ``rollover_ms`` (v0.4, A-1, decision: ``ts >= rollover_ms``, so every exit that pays swap under ``costs.rollovers`` is flagged; 17:00 New York, column 6 of the day
  table; the rule itself is unchanged, only the reason is). ``END_OF_TEST`` is never renamed. v0.5 (D-102): the label
  is ``DATA_DEFECT`` / ``SL_DATA_DEFECT`` (v0.4: ``LATE_EXIT`` / ``SL_LATE``), because scheduled closes are now handled
  by the day table (``exit`` = 15 minutes before an earlier scheduled close, ``f2_windows``), so what is left is a hole
  in the data. The trade stays in the result at the price it got (conservative); G9 counts them and the run is
  UNEXPLAINED only when they are MORE than 2% of the entries (``g9_data_defects``). The engines only label it;
  no tick at or after ``exit`` in the data: the position is closed on the LAST tick, ``END_OF_TEST`` (SS-33);
* one trade per day; the table guarantees a day's exit lies before the next day's ``t0`` (checked), so no position is
  open at the start of a day;
* size = 1% of the realised private balance over ``D`` points, floored to the lot step, capped at ``lot_max``; margin
  = ``steps * lot_step * contract * fill / 10**digits / leverage`` against the private balance (SS-37).

Skip reasons (event kind ``SKIP``), checked in this order for a formed signal, at the entry tick (event index
``min(e, last)``):
``WARMUP_DATA`` (event index < ``trade_from``), ``LAST_TICK`` (``e`` is the last tick or does not exist),
``SKIPPED_BLOCKED:gap`` (a blocking gap intersects the closed span ``[t0 - 5 min, ts[e]]`` (v0.4, A-2: nothing after the
entry tick is read), tested as ``in_gap(t0 - late_ms - 1, ts[e])``; when there is no entry tick in time
(``ts[e] - t1 > late_ms``) the span is ``[t0 - 5 min, t1 + 5 min]``, ``in_gap(t0 - late_ms - 1, t1 + late_ms)``; this
contains the gap test of the entry tick pair, so that one is not repeated),
``SKIPPED_BLOCKED:late`` (``B(t0)`` or ``B(t1)`` stale, or ``ts[e] - t1 > late_ms``: no entry tick within 5 minutes,
Q-4), ``SKIPPED_BLOCKED:P1`` .. ``:P3`` (``blocked[e] != 0``), ``SKIPPED_COST`` (L3: ``D < cost_mult * s_med``),
``SKIPPED_BEYOND_LEVEL`` (``D <= 0``, or the stop is already reached on the entry tick: long ``bid[e] <= stop``,
short ``ask[e] >= stop``, SS-34 / SS-49), ``SKIPPED_SIZE`` (below the minimum lot), ``SKIPPED_MARGIN``. ``late`` is
placed after ``gap`` so that a catalogued outage is reported as a gap, and before the policy because the policy flag
belongs to a tick that must exist and be in time. Every signal produces exactly one ENTRY or SKIP event; a day with no
signal produces none (only its ``days`` row).

``Log.days`` tuple, one per table day, in table order::

    (day_key, ts_b0, ts_b1, b0, b1, window_min, window_max, n_window, m20, r, decision, reason)

``ts_b0`` / ``ts_b1`` = timestamp of the tick that gives ``B(t0)`` / ``B(t1)`` and ``b0`` / ``b1`` their SIGNAL (raw)
bids (-1 / 0 when there is no tick at or before the instant, stale values are reported as they are); ``window_min`` /
``window_max`` = 0 and ``n_window`` = 0 when the window holds no tick; ``m20`` = float of the integer median, NaN
during warm-up; ``r = b1 - b0`` (0 when either B does not exist). ``decision`` / ``reason``: ``NO_SIGNAL`` with
``THIN_WINDOW`` | ``WARMUP_M20`` | ``NO_B`` | ``R_ZERO`` | ``BELOW_K`` (in this order of precedence); ``ENTRY`` with ``SIGNAL``; ``SKIP`` with one of the skip reasons.

``Log.events`` tuple: ``(tick index, ts_ms, kind, side, price, stop, lot steps, reason)`` with kind in ENTRY, EXIT,
SKIP, RISK_ALERT and side ``L`` | ``S``. ``price``: the fill (ENTRY), the exit price (EXIT), the would-be fill (SKIP,
at the event tick), the exit-side quote (RISK_ALERT). ``stop``: the stop (ENTRY, EXIT, RISK_ALERT) or, for a SKIP, the
candidate stop when it was computed (``SKIPPED_COST`` and later) else 0. ``steps``: lot steps (ENTRY, EXIT,
RISK_ALERT, and SKIP for ``SKIPPED_SIZE`` / ``SKIPPED_MARGIN``) else 0. Reasons: ENTRY ``SIGNAL``; EXIT ``SL`` |
``TIME_EXIT`` | ``END_OF_TEST`` | ``DATA_DEFECT`` | ``SL_DATA_DEFECT``; RISK_ALERT ``MARGIN_LEVEL``. There is no SIGNAL event kind (the ``days`` row holds the
signal).

Risk invariant monitor (plan section 7): on EVERY tick with an open position (from the entry tick to the exit tick,
both included, evaluated before the exit is booked) the margin level ``100 * equity / margin`` is compared with 100,
``equity`` = private balance + the open result at the exit-side raw quote. ``level <= 100`` appends a ``RISK_ALERT``
event. It should never fire; a run that contains one is ``UNEXPLAINED`` (G0).

NEW HYPOTHESES MUST SET ``Spec.margin_covers_stop=True`` (audit F-4). Without it an entry only needs the margin to fit the
balance, so the equity can fall to the margin before the stop is hit. The default stays False ONLY so that the frozen F1-F4
decision logs reproduce; the same field drives the matching ``*_nautilus`` version.

``Log.costs`` tuple, one per closed position (SS-50, first-wave format): ``(exit tick index, entry_slip_points,
exit_slip_points, swap_weight, swap_usd, commission_usd)``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON

K_VALUES = (Fraction(1, 2), Fraction(1), Fraction(3, 2))
S_MED_FROZEN = {"EURUSD": 7, "GBPUSD": 9, "XAUUSD": 163}  # LONDON-session spread medians, points (B3, frozen)
SCAN_BLOCK = 4_000_000  # ticks examined at a time when looking for the stop

DATA_DEFECT_REASONS = ("DATA_DEFECT", "SL_DATA_DEFECT")
G9_MAX_SHARE = Fraction(2, 100)  # D-102: UNEXPLAINED only when data-defect exits are MORE than 2% of the entries

SKIP_REASONS = ("WARMUP_DATA", "LAST_TICK", "SKIPPED_BLOCKED:gap", "SKIPPED_BLOCKED:late", "SKIPPED_BLOCKED:P1",
                "SKIPPED_BLOCKED:P2", "SKIPPED_BLOCKED:P3", "SKIPPED_COST", "SKIPPED_BEYOND_LEVEL", "SKIPPED_SIZE",
                "SKIPPED_MARGIN")


@dataclass(frozen=True)
class Spec:
    digits: int
    contract_size: float  # units of the base asset in one lot
    s_med: int  # frozen London-session median spread in points (EURUSD 7, GBPUSD 9, XAUUSD 163)
    lot_step: float = 0.01
    lot_min: float = 0.01
    lot_max: float = 200.0
    leverage: float = 100.0
    start_balance: float = 10_000.0
    risk: float = 0.01
    cost_mult: int = 15  # L3: skip when D < cost_mult * s_med
    late_ms: int = 300_000  # 5 minutes: staleness of B(t), latest entry tick after t1, gap look-around
    m20_days: int = 20
    min_minutes: int = 50  # v0.4 A-4: distinct UTC minutes with a tick inside [t0, t1) for a day to count
    margin_covers_stop: bool = False  # new hypotheses: True (audit F-4): also SKIPPED_MARGIN when the equity at the stop would not exceed the margin


@dataclass(frozen=True)
class Variant:
    """One registered trial: ``k`` in {1/2, 1, 3/2}, kept as an exact rational."""

    k: Fraction

    def __post_init__(self) -> None:
        if self.k not in K_VALUES:
            raise ValueError(f"k must be one of {[str(k) for k in K_VALUES]}, got {self.k!r}")

    @classmethod
    def of(cls, k: float) -> Variant:
        """``Variant.of(0.5)``: 0.5, 1.0 and 1.5 are exact binary fractions, so the conversion loses nothing."""
        return cls(Fraction(k))


@dataclass
class Log:
    events: list[tuple[int, int, str, str, int, int, int, str]] = field(default_factory=list)
    days: list[tuple[str, int, int, int, int, int, int, int, float, int, str, str]] = field(default_factory=list)
    costs: list[tuple[int, int, int, int, float, float]] = field(default_factory=list)
    # events: tick index, ts_ms, kind (ENTRY | EXIT | SKIP | RISK_ALERT), side (L | S), price, stop, lot steps, reason
    # days:   day_key, ts_b0, ts_b1, b0, b1, window_min, window_max, n_window, m20, r, decision, reason
    # costs:  exit tick index, entry slip (points), exit slip (points), swap weight, swap_usd, commission_usd


def g9_data_defects(log: Log, reasons: Sequence[str] = DATA_DEFECT_REASONS) -> dict[str, int | bool | str]:
    """G9 (D-102): data-defect exits against entries; ``unexplained`` iff ``defects / entries > 2%`` (exact rational).

    The ONE implementation of the gate (D-109, audit L-17): the F1 / F3 / F4 families call it with their own label set."""
    entries = sum(1 for e in log.events if e[2] == "ENTRY")
    defects = sum(1 for e in log.events if e[2] == "EXIT" and e[7] in reasons)
    unexplained = entries > 0 and Fraction(defects, entries) > G9_MAX_SHARE
    return {"entries": entries, "data_defect_exits": defects, "unexplained": unexplained,
            "share": f"{defects}/{entries}" if entries else "0/0"}


def round_half_up(x: float) -> int:
    return math.floor(x + 0.5)


def median_points(values: Sequence[int]) -> int:
    """Median of integer ranges; an even count gives ``round_half_up`` of the mean of the middle pair (TQ-3), in integers."""
    s = sorted(values)
    n = len(s)
    if n == 0:
        raise ValueError("median of nothing")
    if n % 2:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2] + 1) // 2


def _first_beyond(px: np.ndarray, start: int, end: int, level: int, below: bool) -> int:
    """First index in ``[start, end]`` (inclusive) with ``px <= level`` (``below``) or ``px >= level``; -1 if none."""
    at = start
    while at <= end:
        stop = min(at + SCAN_BLOCK, end + 1)
        seg = px[at:stop]
        hit = np.flatnonzero(seg <= level if below else seg >= level)
        if hit.size:
            return at + int(hit[0])
        at = stop
    return -1


def run(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, windows: Sequence[Sequence[int | str]], spec: Spec,
        variant: Variant, trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None,
        costs: Costs | None = None, blocked: np.ndarray | None = None, *, signal_bid: np.ndarray | None = None) -> Log:
    """Replay. ``windows``: rows ``(day_key, t0_ms, t1_ms, exit_ms, dst_offset_min, rollover_ms)`` of
    ``f2_windows.build_days``, sorted.

    ``trade_from``: first tick index on which an entry may be sent (earlier days still feed the M20 history).
    ``in_gap(ts_prev_ms, ts_ms)``: the data-policy gap test (``None`` = no gaps), used on the closed span
    ``[t0 - late_ms, ts[e]]`` (``[t0 - late_ms, t1 + late_ms]`` without an entry tick in time), see the module docstring.
    ``costs`` (SS-50): ``None`` is ``costs.ZERO``. ``blocked``: the per-tick data-policy array (``None`` = P0), read as
    ``int(blocked[e])`` on the entry tick only (exits are never blocked). ``signal_bid`` (A-3): the raw bid per tick the
    signal and M20 are computed from; ``None`` = ``bid`` (right for every view without spread stress).
    """
    cst = ZERO if costs is None else costs
    n = len(ts_ms)
    if n == 0:
        raise ValueError("f2_reference.run: no ticks")
    if len(bid) != n or len(ask) != n:
        raise ValueError("f2_reference.run: ts_ms, bid and ask differ in length")
    sig = bid if signal_bid is None else signal_bid
    if len(sig) != n:
        raise ValueError("f2_reference.run: signal_bid and ts_ms differ in length")
    last = n - 1
    log = Log()
    scale = 10**spec.digits
    step_value = spec.contract_size * spec.lot_step / scale  # account currency per point for one lot step
    min_steps = round_half_up(spec.lot_min / spec.lot_step)
    max_steps = round_half_up(spec.lot_max / spec.lot_step)
    k_num, k_den = variant.k.numerator, variant.k.denominator
    late = spec.late_ms
    history: list[int] = []  # window ranges (points) of the completed days whose window was not thin (A-4)
    balance = spec.start_balance
    prev_exit = -1

    for row in windows:
        key = str(row[0])
        t0, t1, exit_ms = int(row[1]), int(row[2]), int(row[3])
        if len(row) < 6:
            raise ValueError(f"day table row {key}: the rollover_ms column (index 5) is missing")
        rollover = int(row[5])
        if not (t0 < t1 and t1 + late < exit_ms and prev_exit < t0):
            raise ValueError(f"day table row {key}: need t0 < t1, t1 + late_ms < exit and the previous exit before t0")
        prev_exit = exit_ms
        lo = int(np.searchsorted(ts_ms, t0, side="left"))
        hi = int(np.searchsorted(ts_ms, t1, side="left"))  # window ticks: lo .. hi - 1
        i0 = int(np.searchsorted(ts_ms, t0, side="right")) - 1  # B(t0)
        e = int(np.searchsorted(ts_ms, t1, side="right"))  # first tick after t1; B(t1) is tick e - 1
        i1 = e - 1
        n_window = hi - lo
        w_min = w_max = 0
        n_minutes = 0
        if n_window > 0:
            seg = sig[lo:hi]
            w_min, w_max = int(seg.min()), int(seg.max())
            minutes = ts_ms[lo:hi] // 60_000  # sorted, so the distinct count is the number of changes + 1
            n_minutes = 1 + int(np.count_nonzero(np.diff(minutes)))
        thin = n_minutes < spec.min_minutes
        ts_b0, b0 = (int(ts_ms[i0]), int(sig[i0])) if i0 >= 0 else (-1, 0)
        ts_b1, b1 = (int(ts_ms[i1]), int(sig[i1])) if i1 >= 0 else (-1, 0)
        stale0 = i0 < 0 or t0 - ts_b0 > late
        stale1 = i1 < 0 or t1 - ts_b1 > late
        r = b1 - b0 if i0 >= 0 and i1 >= 0 else 0
        m20 = 0
        decision, reason = "NO_SIGNAL", ""
        have_m20 = len(history) >= spec.m20_days
        if have_m20:
            m20 = median_points(history[-spec.m20_days:])
        if thin:
            reason = "THIN_WINDOW"
        elif not have_m20:
            reason = "WARMUP_M20"
        else:
            if i0 < 0 or i1 < 0:
                reason = "NO_B"
            elif r == 0:
                reason = "R_ZERO"
            elif abs(r) * k_den < k_num * m20:
                reason = "BELOW_K"
            else:
                decision = "SIGNAL"
        if decision == "SIGNAL":
            long = r > 0
            side = "L" if long else "S"
            ev = min(e, last)  # event tick: the entry candidate, or the last tick when there is none
            fill = int(ask[ev]) if long else int(bid[ev])
            dist = m20
            stop = fill - dist if long else fill + dist
            n_steps = 0
            skip = ""
            skip_stop = 0
            if ev < trade_from:
                skip = "WARMUP_DATA"
            elif e >= last:
                skip = "LAST_TICK"
            elif in_gap is not None and in_gap(t0 - late - 1, int(ts_ms[e]) if int(ts_ms[e]) - t1 <= late else t1 + late):
                skip = "SKIPPED_BLOCKED:gap"  # A-2: the span ends at the entry tick (at t1 + late without one in time)
            elif stale0 or stale1 or int(ts_ms[e]) - t1 > late:
                skip = "SKIPPED_BLOCKED:late"
            elif blocked is not None and int(blocked[e]) != 0:  # data policy (SS-35): the signal is dropped
                skip = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(blocked[e])]
            else:
                skip_stop = stop
                eb, ea = int(bid[e]), int(ask[e])
                if dist < spec.cost_mult * spec.s_med:
                    skip = "SKIPPED_COST"
                elif dist <= 0 or ((eb <= stop) if long else (ea >= stop)):  # SS-34 / SS-49
                    skip = "SKIPPED_BEYOND_LEVEL"
                else:
                    n_steps = min(math.floor(spec.risk * balance / (dist * step_value) + 1e-9), max_steps)
                    margin = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                    if n_steps < min_steps:
                        skip = "SKIPPED_SIZE"
                    elif margin > balance or (spec.margin_covers_stop and margin >= balance - dist * n_steps * step_value):
                        skip = "SKIPPED_MARGIN"
            if skip:
                steps_shown = n_steps if skip in ("SKIPPED_SIZE", "SKIPPED_MARGIN") else 0
                log.events.append((ev, int(ts_ms[ev]), "SKIP", side, fill, skip_stop, steps_shown, skip))
                decision, reason = "SKIP", skip
            else:
                decision, reason = "ENTRY", "SIGNAL"
                entry_ms = int(ts_ms[e])
                log.events.append((e, entry_ms, "ENTRY", side, fill, stop, n_steps, "SIGNAL"))
                entry_booked = cst.exec_price(fill, long, int(ask[e]) - int(bid[e]))
                x = int(np.searchsorted(ts_ms, exit_ms, side="left"))  # first tick at or after the time exit
                scan_end = min(x, last)
                px = bid if long else ask
                j = _first_beyond(px, e + 1, scan_end, stop, below=long)
                if j >= 0:
                    exit_reason = "SL"
                elif x <= last:
                    j, exit_reason = x, "TIME_EXIT"
                else:
                    j, exit_reason = last, "END_OF_TEST"  # SS-33
                if exit_reason != "END_OF_TEST" and int(ts_ms[j]) >= rollover:  # A-1: a label only, the exit rule is unchanged
                    exit_reason = "SL_DATA_DEFECT" if exit_reason == "SL" else "DATA_DEFECT"
                side_sign = 1 if long else -1
                margin = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                at = e
                while at <= j:  # risk invariant monitor, block by block over the ticks the position was open
                    end = min(at + SCAN_BLOCK, j + 1)
                    quote = px[at:end].astype(np.float64)
                    equity = balance + side_sign * (quote - fill) * n_steps * step_value
                    for off in np.flatnonzero(equity <= margin):
                        idx = at + int(off)
                        log.events.append((idx, int(ts_ms[idx]), "RISK_ALERT", side, int(px[idx]), stop, n_steps, "MARGIN_LEVEL"))
                    at = end
                exit_price = int(px[j])
                exit_spread = int(ask[j]) - int(bid[j])
                exit_booked = cst.exec_price(exit_price, not long, exit_spread)  # a short closes by buying
                weight, swap = cst.swap_for(side_sign, entry_ms, int(ts_ms[j]), n_steps, step_value, fill)
                commission = cst.commission_usd(n_steps, spec.lot_step)
                balance += side_sign * (exit_booked - entry_booked) * n_steps * step_value + swap - commission
                log.costs.append((j, abs(entry_booked - fill), abs(exit_booked - exit_price), weight, swap, commission))
                log.events.append((j, int(ts_ms[j]), "EXIT", side, exit_price, stop, n_steps, exit_reason))
        log.days.append((key, ts_b0, ts_b1, b0, b1, w_min, w_max, n_window, float(m20) if have_m20 else math.nan,
                         r, decision, reason))
        if not thin:
            history.append(w_max - w_min)
    return log
