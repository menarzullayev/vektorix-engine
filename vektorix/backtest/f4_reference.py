"""Engine-neutral reference for F4, the in-week trend closed on Friday (F1_F3_F4_SPEC_DRAFT v0.2, D-106).

PARITY TOOL, NOT A BACKTEST. Conventions of ``f2_reference`` are inherited (integer points, private balance only for
sizing, costs through ``costs.exec_price``, L3, the risk monitor). F4 holds positions over weekday rollovers, so the
swap of the cost view is booked for every rollover crossed (``costs.swap_weight``).

Day table: the F2 table (``f2_windows`` rows ``(day_key, t0, t1, exit, dst, rollover)``). D1 BAR of table day ``i``:
the ticks with ``rollover[i-1] < ts <= rollover[i]`` (New York 17:00 to 17:00; the first bar starts with the data);
a bar without a tick does not exist (``NO_BAR``) and is not counted. Bar values from the RAW bid (A-3): ``H``, ``L``,
``C`` (the last bid of the bar).

* ``TR`` = ``max(H - L, |H - C_prev|, |L - C_prev|)`` from the second bar on. ATR = Wilder(20) in FIXED POINT
  (1e-6 point, integers, identical in every engine): ``A_20 = (sum(TR_1..20) * 10**6 + 10) // 20``, then
  ``A = (19 * A + TR * 10**6 + 10) // 20``; stop distance ``D = (2 * A + 500_000) // 10**6`` (2 x ATR, half up);
* signal at the close of a bar ``d``: ``R = C_d - C_{d-N}`` (N bars back), long ``R > 0``, short ``R < 0``. Needs
  ``max(N, 20) + 1`` bars (``WARMUP_BARS``);
* ENTRY only on the closes of a Monday, Tuesday or Wednesday bar (London date of the table row), when flat:
  the entry tick is the first tick with ``ts >= reopen`` (``reopen`` = the close + 1 ms for EURUSD / GBPUSD, the end of the
  gold daily break, 18:02 New York, for XAUUSD) and ``ts <= reopen + late_ms`` (5 min), else ``SKIPPED_BLOCKED:late``.
  Long at ask, short at bid of that tick. Stop ``fill -+ D``;
* a week with a calendar-known closure between the entry date (exclusive) and the Friday (inclusive) is not entered
  (``SKIPPED_HOLIDAY_WEEK``): 25 December, 1 January, for gold the US early-close days and Good Friday, for forex 24
  and 31 December (all weekdays; ``f2_windows`` calendar);
* EXIT, first of: the stop (server stop, tick price); the opposite signal at a later bar close (``SIGNAL_EXIT``, at
  the first tick at or after that bar's ``reopen``); the time exit at the first tick at or after ``week_exit`` = the exit
  instant of the FRIDAY of the entry's ISO week from the calendar alone, ``f2_windows.make_day(friday, symbol).exit_ms``
  (20:45 UTC, or 15 minutes before an earlier scheduled close; a Friday on which the symbol does not trade at all falls
  back to the previous weekday), whatever the data-derived day table holds (D-109, audit M-2); never before the first tick
  after the entry; ``END_OF_TEST``. The 5-trading-day limit (L4) never binds: entries are Monday..Wednesday evenings
  and the Friday exit comes first;
* DATA_DEFECT (D-109, audit M-3): a time or signal exit whose tick is more than ``late_ms`` (5 min) after its planned
  instant (``week_exit`` or the reopen) is ``DATA_DEFECT``, whatever the catalogue says (``in_gap`` is not used for labels).
  A stop is never relabelled: a stop filled through a gap is an execution risk, not a data defect (no ``SL_DATA_DEFECT``
  in F4);
* skip order at the entry candidate: ``WARMUP_DATA``, ``LAST_TICK``, ``SKIPPED_HOLIDAY_WEEK``,
  ``SKIPPED_BLOCKED:gap`` (a blocking gap intersects ``[close - 5 min, ts(entry)]``), ``SKIPPED_BLOCKED:late``,
  ``SKIPPED_BLOCKED:P*``, ``SKIPPED_COST`` (``D < 15 * s_med``), ``SKIPPED_BEYOND_LEVEL``, ``SKIPPED_SIZE``,
  ``SKIPPED_MARGIN``.

``Log.days``: one row per table day ``(day_key, n_bar, H, L, C, tr, atr_fp, r, decision, reason)``; decision
``NO_SIGNAL`` with ``NO_BAR`` | ``WARMUP_BARS`` | ``NOT_ENTRY_DAY`` | ``IN_POSITION`` | ``R_ZERO``; ``ENTRY`` / ``SKIP``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta

import numpy as np

from vektorix.backtest import f2_windows as w
from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.f1_reference import Log, g9_data_defects
from vektorix.backtest.f1_reference import Spec as _F1Spec
from vektorix.backtest.f2_reference import S_MED_FROZEN, SCAN_BLOCK, _first_beyond, round_half_up

N_VALUES = (10, 20, 60)
ATR_DAYS = 20
FP = 10**6
DATA_DEFECT_REASONS = ("DATA_DEFECT",)  # F4 labels only late time / signal exits (D-109)
GOLD_REOPEN_NY = (18, 2)
__all__ = ["N_VALUES", "S_MED_FROZEN", "Log", "Spec", "Variant", "g9_data_defects", "known_closures", "run"]


class Spec(_F1Spec):
    pass


def make_spec(digits: int, contract_size: float, s_med: int, symbol: str) -> Spec:
    spec = Spec(digits=digits, contract_size=contract_size, s_med=s_med)
    object.__setattr__(spec, "symbol", symbol)
    return spec


class Variant:
    def __init__(self, n: int) -> None:
        if n not in N_VALUES:
            raise ValueError(f"N must be one of {N_VALUES}, got {n!r}")
        self.n = n

    @classmethod
    def of(cls, n: int) -> Variant:
        return cls(int(n))


def known_closures(symbol: str, year: int) -> frozenset[date]:
    """Calendar-known weekday closures (full or early) of ``symbol`` in ``year`` (D-106, Q-F4-4)."""
    days = {date(year, 12, 25), date(year, 1, 1)}
    if symbol == "XAUUSD":
        days |= set(w.us_early_close_days(year)) | {w.good_friday(year)}
    else:
        days |= {date(year, 12, 24), date(year, 12, 31)}
    return frozenset(d for d in days if d.weekday() < 5)


def reopen_ms(day_key: str, rollover: int, symbol: str) -> int:
    if symbol != "XAUUSD":
        return rollover + 1  # the first tick strictly after the bar close (a tick ON the close belongs to the bar)
    d = date.fromisoformat(day_key)
    return w._utc_ms(datetime(d.year, d.month, d.day, *GOLD_REOPEN_NY, tzinfo=w.NEW_YORK))


def week_exit_ms(day: date, symbol: str) -> int:
    """Exit instant of the ISO week of ``day``: the Friday's ``exit_ms`` from the calendar (D-109, audit M-2); a Friday with no
    trading at all (gold on Good Friday) falls back to the previous weekday."""
    d = day + timedelta(days=4 - day.weekday())
    while w.scheduled_full_closure(d, symbol):
        d -= timedelta(days=1)
    return w.make_day(d, symbol).exit_ms


def week_exits(windows: Sequence[Sequence[int | str]], symbol: str) -> dict[tuple[int, int], int]:
    """ISO (year, week) of every table row -> the calendar exit of that week (the table's own thinning is irrelevant)."""
    out: dict[tuple[int, int], int] = {}
    for r in windows:
        d = date.fromisoformat(str(r[0]))
        iso = d.isocalendar()
        if (iso[0], iso[1]) not in out:
            out[(iso[0], iso[1])] = week_exit_ms(d, symbol)
    return out


def holiday_week(entry: date, symbol: str) -> bool:
    friday = entry + timedelta(days=4 - entry.weekday())
    known = known_closures(symbol, entry.year) | known_closures(symbol, friday.year)
    return any(entry < d <= friday for d in known)


def run(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, windows: Sequence[Sequence[int | str]], spec: Spec,
        variant: Variant, trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None,
        costs: Costs | None = None, blocked: np.ndarray | None = None, *, signal_bid: np.ndarray | None = None) -> Log:
    cst = ZERO if costs is None else costs
    symbol = getattr(spec, "symbol", None)
    if symbol not in w.SYMBOLS:
        raise ValueError("f4_reference.run: build the spec with make_spec(..., symbol)")
    n = len(ts_ms)
    if n == 0:
        raise ValueError("f4_reference.run: no ticks")
    if len(bid) != n or len(ask) != n:
        raise ValueError("f4_reference.run: ts_ms, bid and ask differ in length")
    sig = bid if signal_bid is None else signal_bid
    if len(sig) != n:
        raise ValueError("f4_reference.run: signal_bid and ts_ms differ in length")
    last = n - 1
    log = Log()
    scale = 10**spec.digits
    step_value = spec.contract_size * spec.lot_step / scale
    min_steps = round_half_up(spec.lot_min / spec.lot_step)
    max_steps = round_half_up(spec.lot_max / spec.lot_step)
    late = spec.late_ms
    weeks = week_exits(windows, symbol)
    need = max(variant.n, ATR_DAYS) + 1
    closes: list[int] = []
    trs: list[int] = []
    atr = -1  # fixed point; -1 until 20 TRs exist
    balance = spec.start_balance
    pos = 0  # +1 / -1
    entry_fill = stop = steps = 0
    entry_ms = 0
    entry_booked = 0
    week_exit = 0
    margin_open = 0.0
    prev_roll = -(2**62)
    i_scan = 0  # first tick index not yet examined for the stop / time exit of the open position
    mon_from = 0  # first tick index of the open position not yet risk-monitored

    def book_exit(j: int, reason: str) -> None:
        nonlocal balance, pos
        long = pos > 0
        px = bid if long else ask
        side = "L" if long else "S"
        at = mon_from
        while at <= j:  # risk monitor over the ticks not yet monitored
            end = min(at + SCAN_BLOCK, j + 1)
            equity = balance + pos * (px[at:end].astype(np.float64) - entry_fill) * steps * step_value
            for off in np.flatnonzero(equity <= margin_open):
                idx = at + int(off)
                log.events.append((idx, int(ts_ms[idx]), "RISK_ALERT", side, int(px[idx]), stop, steps, "MARGIN_LEVEL"))
            at = end
        exit_price = int(px[j])
        exit_booked = cst.exec_price(exit_price, not long, int(ask[j]) - int(bid[j]))
        weight, swap = cst.swap_for(pos, entry_ms, int(ts_ms[j]), steps, step_value, entry_fill)
        commission = cst.commission_usd(steps, spec.lot_step)
        balance += pos * (exit_booked - entry_booked) * steps * step_value + swap - commission
        log.costs.append((j, abs(entry_booked - entry_fill), abs(exit_booked - exit_price), weight, swap, commission))
        log.events.append((j, int(ts_ms[j]), "EXIT", side, exit_price, stop, steps, reason))
        pos = 0

    def run_position_until(limit_ms: int) -> None:
        """Advance the open position over the ticks with ts < limit_ms: stop or the weekly time exit."""
        nonlocal i_scan
        if pos == 0:
            return
        long = pos > 0
        px = bid if long else ask
        end_idx = int(np.searchsorted(ts_ms, limit_ms, side="left")) - 1  # last tick before limit
        # first tick at or after the weekly exit, never before the first tick after the entry (a week whose last table
        # day precedes the entry, the end of the table, exits on the next tick)
        x = max(int(np.searchsorted(ts_ms, week_exit, side="left")), i_scan)
        scan_end = min(end_idx, x, last)
        j = _first_beyond(px, i_scan, scan_end, stop, below=long) if i_scan <= scan_end else -1
        if j >= 0:
            book_exit(j, "SL")
            return
        if x <= end_idx and x <= last:
            late_exit = int(ts_ms[x]) - week_exit > late
            book_exit(x, "DATA_DEFECT" if late_exit else "TIME_EXIT")
            return
        i_scan = max(i_scan, scan_end + 1)

    for row in windows:
        key = str(row[0])
        roll = int(row[5])
        if not prev_roll < roll:
            raise ValueError(f"day table row {key}: rollovers must increase")
        a = int(np.searchsorted(ts_ms, prev_roll, side="right"))
        z = int(np.searchsorted(ts_ms, roll, side="right"))  # bar ticks a .. z - 1
        prev_roll = roll
        run_position_until(roll + 1)  # the position lives through this bar (stop / weekly exit), bar close included
        n_bar = z - a
        if n_bar == 0:
            log.days.append((key, 0, 0, 0, 0, 0, atr, 0, "NO_SIGNAL", "NO_BAR"))
            continue
        seg = sig[a:z]
        hh, ll, cc = int(seg.max()), int(seg.min()), int(sig[z - 1])
        tr = 0
        if closes:
            pc = closes[-1]
            tr = max(hh - ll, abs(hh - pc), abs(ll - pc))
            trs.append(tr)
            if len(trs) == ATR_DAYS:
                atr = (sum(trs) * FP + ATR_DAYS // 2) // ATR_DAYS
            elif len(trs) > ATR_DAYS:
                atr = ((ATR_DAYS - 1) * atr + tr * FP + ATR_DAYS // 2) // ATR_DAYS
        closes.append(cc)
        r = 0
        decision, reason = "NO_SIGNAL", ""
        reo = reopen_ms(key, roll, symbol)
        if len(closes) < need or atr < 0:
            reason = "WARMUP_BARS"
        else:
            r = cc - closes[-1 - variant.n]
            if pos != 0:
                if r != 0 and (r > 0) != (pos > 0):  # opposite signal: close at the first tick at or after reopen
                    x = int(np.searchsorted(ts_ms, reo, side="left"))
                    run_position_until(reo)
                    if pos != 0 and i_scan <= x <= last:
                        px_x = int((bid if pos > 0 else ask)[x])
                        if (px_x <= stop) if pos > 0 else (px_x >= stop):  # protective first on the exit tick
                            book_exit(x, "SL")
                        else:
                            late_exit = int(ts_ms[x]) - reo > late
                            book_exit(x, "DATA_DEFECT" if late_exit else "SIGNAL_EXIT")
                reason = "IN_POSITION"
            elif date.fromisoformat(key).weekday() > 2:
                reason = "NOT_ENTRY_DAY"
            elif r == 0:
                reason = "R_ZERO"
            else:
                decision = "SIGNAL"
        if decision == "SIGNAL":
            long = r > 0
            side = "L" if long else "S"
            e = int(np.searchsorted(ts_ms, reo, side="left"))
            ev = min(e, last)
            fill = int(ask[ev]) if long else int(bid[ev])
            dist = (2 * atr + FP // 2) // FP
            stp = fill - dist if long else fill + dist
            skip, n_steps, skip_stop = "", 0, 0
            if ev < trade_from:
                skip = "WARMUP_DATA"
            elif e >= last:
                skip = "LAST_TICK"
            elif holiday_week(date.fromisoformat(key), symbol):
                skip = "SKIPPED_HOLIDAY_WEEK"
            elif in_gap is not None and in_gap(roll - late - 1, int(ts_ms[e]) if int(ts_ms[e]) - reo <= late else reo + late):
                skip = "SKIPPED_BLOCKED:gap"
            elif int(ts_ms[e]) - reo > late:
                skip = "SKIPPED_BLOCKED:late"
            elif blocked is not None and int(blocked[e]) != 0:
                skip = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(blocked[e])]
            else:
                skip_stop = stp
                eb, ea = int(bid[e]), int(ask[e])
                if dist < spec.cost_mult * spec.s_med:
                    skip = "SKIPPED_COST"
                elif dist <= 0 or ((eb <= stp) if long else (ea >= stp)):
                    skip = "SKIPPED_BEYOND_LEVEL"
                else:
                    n_steps = min(math.floor(spec.risk * balance / (dist * step_value) + 1e-9), max_steps)
                    mrg = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                    if n_steps < min_steps:
                        skip = "SKIPPED_SIZE"
                    elif mrg > balance or (spec.margin_covers_stop and mrg >= balance - dist * n_steps * step_value):
                        skip = "SKIPPED_MARGIN"
            if skip:
                shown = n_steps if skip in ("SKIPPED_SIZE", "SKIPPED_MARGIN") else 0
                log.events.append((ev, int(ts_ms[ev]), "SKIP", side, fill, skip_stop, shown, skip))
                decision, reason = "SKIP", skip
            else:
                decision, reason = "ENTRY", "SIGNAL"
                pos, entry_fill, stop, steps = (1 if long else -1), fill, stp, n_steps
                entry_ms = int(ts_ms[e])
                entry_booked = cst.exec_price(fill, long, int(ask[e]) - int(bid[e]))
                iso = date.fromisoformat(key).isocalendar()
                week_exit = weeks[(iso[0], iso[1])]
                margin_open = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                log.events.append((e, entry_ms, "ENTRY", side, fill, stp, n_steps, "SIGNAL"))
                px = bid if long else ask
                equity = balance + pos * (int(px[e]) - fill) * steps * step_value
                if equity <= margin_open:
                    log.events.append((e, entry_ms, "RISK_ALERT", side, int(px[e]), stop, steps, "MARGIN_LEVEL"))
                i_scan = e + 1  # the stop never sees the entry tick
                mon_from = e + 1
        log.days.append((key, n_bar, hh, ll, cc, tr, atr, r, decision, reason))
    if pos != 0:  # the table ended: run to the weekly exit or the last tick
        run_position_until(2**62)
        if pos != 0:
            book_exit(last, "END_OF_TEST")
    return log
