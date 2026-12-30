"""Engine-neutral reference for F3, the session overreaction reversal (F1_F3_F4_SPEC_DRAFT v0.2, D-106).

PARITY TOOL, NOT A BACKTEST. Conventions of ``f2_reference`` / ``f1_reference`` are inherited (integer points, private
balance only for sizing, costs through ``costs.exec_price``, the skip order, L3, ``*DATA_DEFECT`` labels, G9).

The day table is the F2 table (``f2_windows``: ``t0`` = London 08:00 = session open, ``exit``, ``rollover``).
Per day:
* ``O`` = raw bid of the last tick with ``ts <= t0``; none, or older than ``late_ms`` (5 min): ``NO_SIGNAL`` /
  ``NO_OPEN``;
* session ``[t0, t0 + 6 h)``; its range (raw bid ``max - min``) enters the history after the day when its ticks fall on at
  least ``min_minutes`` (300) distinct UTC minutes (the current day's own range is never used for its own trade: it is
  only known when the session ends); ``M20s`` = integer median of the last 20 such ranges, previous days only; fewer:
  ``NO_SIGNAL`` / ``WARMUP_M20``;
* trigger (A-3, raw bid): the first session tick AFTER ``t0`` (``ts > t0``; D-109, audit L-6: ticks stamped exactly ``t0``
  belong to the session statistics but cannot trigger, because ``O`` is the last of them and is only known once a later tick
  has arrived, so an online engine cannot trade on them; all three engines follow this) with ``(bid - O) * m.den >= m.num * M20s`` -> SHORT, or
  ``(O - bid) * m.den >= m.num * M20s`` -> LONG; none: ``NO_SIGNAL`` / ``NO_TRIGGER``. ``m`` in {1, 3/2, 2};
* entry on the trigger tick itself: long at ``ask[e]``, short at ``bid[e]``;
* ``D = round_half_up(m * M20s / 2)`` computed in integers as ``(m.num * M20s + m.den) // (2 * m.den)``; stop long
  ``fill - D``, short ``fill + D``;
* target ``O``: a LIMIT, reached when long ``bid >= O`` / short ``ask <= O``, filled at ``O`` with no slippage; the stop
  wins a tick where both are reached; time exit, END_OF_TEST and the DATA_DEFECT labels as in ``f1_reference``;
* skip order at ``e``: ``WARMUP_DATA``, ``LAST_TICK``, ``SKIPPED_BLOCKED:gap`` (``[t0 - 5 min, ts[e]]``),
  ``SKIPPED_BLOCKED:P*``, ``SKIPPED_COST`` (``D < 15 * s_med``), ``SKIPPED_BEYOND_LEVEL`` (``D <= 0``, the stop already
  reached on ``e``, or the target already reached on ``e``), ``SKIPPED_SIZE``, ``SKIPPED_MARGIN``.

``Log.days``: ``(day_key, ts_open, O, n_session, n_minutes, s_min, s_max, m20, trigger_ts, decision, reason)``
(``ts_open`` = -1, ``O`` = 0 without an open tick; session fields 0 without ticks; ``m20`` NaN during warm-up;
``trigger_ts`` = -1 without a trigger).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from fractions import Fraction

import numpy as np

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.f1_reference import Log as _F1Log
from vektorix.backtest.f1_reference import Spec as _F1Spec
from vektorix.backtest.f1_reference import _earliest, g9_data_defects
from vektorix.backtest.f2_reference import (
    S_MED_FROZEN,
    SCAN_BLOCK,
    _first_beyond,
    median_points,
    round_half_up,
)

M_VALUES = (Fraction(1), Fraction(3, 2), Fraction(2))
SESSION_MS = 6 * 3_600_000
__all__ = ["M_VALUES", "S_MED_FROZEN", "Log", "Spec", "Variant", "g9_data_defects", "run"]
Log = _F1Log


class Spec(_F1Spec):
    pass


def make_spec(digits: int, contract_size: float, s_med: int) -> Spec:
    return Spec(digits=digits, contract_size=contract_size, s_med=s_med)


class Variant:
    def __init__(self, m: Fraction) -> None:
        if m not in M_VALUES:
            raise ValueError(f"m must be one of {[str(x) for x in M_VALUES]}, got {m!r}")
        self.m = m

    @classmethod
    def of(cls, m: float) -> Variant:
        return cls(Fraction(m))


M20_DAYS = 20


def run(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, windows: Sequence[Sequence[int | str]], spec: Spec,
        variant: Variant, trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None,
        costs: Costs | None = None, blocked: np.ndarray | None = None, *, signal_bid: np.ndarray | None = None) -> Log:
    """Replay over ``f2_windows`` rows ``(day_key, t0, t1, exit, dst_offset_min, rollover)``."""
    cst = ZERO if costs is None else costs
    n = len(ts_ms)
    if n == 0:
        raise ValueError("f3_reference.run: no ticks")
    if len(bid) != n or len(ask) != n:
        raise ValueError("f3_reference.run: ts_ms, bid and ask differ in length")
    sig = bid if signal_bid is None else signal_bid
    if len(sig) != n:
        raise ValueError("f3_reference.run: signal_bid and ts_ms differ in length")
    last = n - 1
    log = Log()
    scale = 10**spec.digits
    step_value = spec.contract_size * spec.lot_step / scale
    min_steps = round_half_up(spec.lot_min / spec.lot_step)
    max_steps = round_half_up(spec.lot_max / spec.lot_step)
    mn, md = variant.m.numerator, variant.m.denominator
    history: list[int] = []
    balance = spec.start_balance
    prev_exit = -1

    for row in windows:
        key = str(row[0])
        t0, exit_ms, rollover = int(row[1]), int(row[3]), int(row[5])
        s_end = t0 + SESSION_MS
        if not (t0 < s_end <= exit_ms and prev_exit < t0):
            raise ValueError(f"day table row {key}: need t0 + 6 h <= exit and the previous exit before t0")
        prev_exit = exit_ms
        io = int(np.searchsorted(ts_ms, t0, side="right")) - 1  # O: last tick at or before t0
        lo = int(np.searchsorted(ts_ms, t0, side="left"))
        hi = int(np.searchsorted(ts_ms, s_end, side="left"))  # session ticks lo .. hi - 1
        n_sess = hi - lo
        s_min = s_max = n_min = 0
        if n_sess > 0:
            seg = sig[lo:hi]
            s_min, s_max = int(seg.min()), int(seg.max())
            n_min = 1 + int(np.count_nonzero(np.diff(ts_ms[lo:hi] // 60_000)))
        ts_open, o = (int(ts_ms[io]), int(sig[io])) if io >= 0 else (-1, 0)
        warm = len(history) < M20_DAYS
        m20 = 0 if warm else median_points(history[-M20_DAYS:])
        decision, reason, trig_ts = "NO_SIGNAL", "", -1
        e = -1
        if warm:
            reason = "WARMUP_M20"
        elif io < 0 or t0 - ts_open > spec.late_ms:
            reason = "NO_OPEN"
        else:
            # short: (bid - O) * md >= mn * m20  <=>  bid >= O + ceil(mn * m20 / md)
            up = o + -(-mn * m20 // md)
            dn = o - -(-mn * m20 // md)
            scan = int(np.searchsorted(ts_ms, t0, side="right"))  # first tick after t0 (ticks at t0 never trigger, L-6)
            e = _earliest(_first_beyond(sig, scan, hi - 1, up, below=False), _first_beyond(sig, scan, hi - 1, dn, below=True))
            if e < 0:
                reason = "NO_TRIGGER"
            else:
                decision, trig_ts = "SIGNAL", int(ts_ms[e])
        if decision == "SIGNAL":
            long = int(sig[e]) <= dn
            side = "L" if long else "S"
            fill = int(ask[e]) if long else int(bid[e])
            dist = (mn * m20 + md) // (2 * md)
            stop = fill - dist if long else fill + dist
            target = o
            skip, n_steps, skip_stop = "", 0, 0
            if e < trade_from:
                skip = "WARMUP_DATA"
            elif e >= last:
                skip = "LAST_TICK"
            elif in_gap is not None and in_gap(t0 - spec.late_ms - 1, int(ts_ms[e])):
                skip = "SKIPPED_BLOCKED:gap"
            elif blocked is not None and int(blocked[e]) != 0:
                skip = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(blocked[e])]
            else:
                skip_stop = stop
                eb, ea = int(bid[e]), int(ask[e])
                if dist < spec.cost_mult * spec.s_med:
                    skip = "SKIPPED_COST"
                elif dist <= 0 or ((eb <= stop or eb >= target) if long else (ea >= stop or ea <= target)):
                    skip = "SKIPPED_BEYOND_LEVEL"
                else:
                    n_steps = min(math.floor(spec.risk * balance / (dist * step_value) + 1e-9), max_steps)
                    margin = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                    if n_steps < min_steps:
                        skip = "SKIPPED_SIZE"
                    elif margin > balance or (spec.margin_covers_stop and margin >= balance - dist * n_steps * step_value):
                        skip = "SKIPPED_MARGIN"
            if skip:
                shown = n_steps if skip in ("SKIPPED_SIZE", "SKIPPED_MARGIN") else 0
                log.events.append((e, int(ts_ms[e]), "SKIP", side, fill, skip_stop, shown, skip))
                decision, reason = "SKIP", skip
            else:
                decision, reason = "ENTRY", "SIGNAL"
                entry_ms = int(ts_ms[e])
                log.events.append((e, entry_ms, "ENTRY", side, fill, stop, n_steps, "SIGNAL"))
                entry_booked = cst.exec_price(fill, long, int(ask[e]) - int(bid[e]))
                x = int(np.searchsorted(ts_ms, exit_ms, side="left"))
                scan_end = min(x, last)
                px = bid if long else ask
                j_sl = _first_beyond(px, e + 1, scan_end, stop, below=long)
                j_tp = _first_beyond(px, e + 1, scan_end, target, below=not long)
                if j_sl >= 0 and (j_tp < 0 or j_sl <= j_tp):
                    j, exit_reason = j_sl, "SL"
                elif j_tp >= 0:
                    j, exit_reason = j_tp, "TP"
                elif x <= last:
                    j, exit_reason = x, "TIME_EXIT"
                else:
                    j, exit_reason = last, "END_OF_TEST"
                if exit_reason != "END_OF_TEST" and int(ts_ms[j]) >= rollover:
                    exit_reason = "DATA_DEFECT" if exit_reason == "TIME_EXIT" else exit_reason + "_DATA_DEFECT"
                side_sign = 1 if long else -1
                margin = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                at = e
                while at <= j:
                    end = min(at + SCAN_BLOCK, j + 1)
                    equity = balance + side_sign * (px[at:end].astype(np.float64) - fill) * n_steps * step_value
                    for off in np.flatnonzero(equity <= margin):
                        idx = at + int(off)
                        log.events.append((idx, int(ts_ms[idx]), "RISK_ALERT", side, int(px[idx]), stop, n_steps, "MARGIN_LEVEL"))
                    at = end
                if exit_reason.startswith("TP"):
                    exit_price = exit_booked = target
                else:
                    exit_price = int(px[j])
                    exit_booked = cst.exec_price(exit_price, not long, int(ask[j]) - int(bid[j]))
                weight, swap = cst.swap_for(side_sign, entry_ms, int(ts_ms[j]), n_steps, step_value, fill)
                commission = cst.commission_usd(n_steps, spec.lot_step)
                balance += side_sign * (exit_booked - entry_booked) * n_steps * step_value + swap - commission
                log.costs.append((j, abs(entry_booked - fill), abs(exit_booked - exit_price), weight, swap, commission))
                log.events.append((j, int(ts_ms[j]), "EXIT", side, exit_price, stop, n_steps, exit_reason))
        log.days.append((key, ts_open, o, n_sess, n_min, s_min, s_max, math.nan if warm else float(m20), trig_ts,  # type: ignore[arg-type]
                         decision, reason))
        if n_min >= spec.min_minutes:
            history.append(s_max - s_min)
    return log
