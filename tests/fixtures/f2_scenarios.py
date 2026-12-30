"""Synthetic F2 scenarios (implementation plan 4.2, S-01 .. S-11) shared by the reference, Nautilus and MT5 tests.

Every builder returns a ``Scenario``: ticks (``ts`` / ``bid`` / ``ask`` int64), the day table (``windows``), the
engine inputs that are not ticks (``spec``, ``k``, ``in_gap``, ``blocked``, ``trade_from``) and the EXPECTED decisions,
worked out by hand (see the comment above each builder): ``expected_days`` (day_key -> (decision, reason) of the
``days`` table), ``expected_m20``, ``expected_events`` (the ``(kind, side, reason)`` projection of the event list, in
order) and ``expected_prices`` (price of every ENTRY / EXIT event, in order). An engine passes a scenario when its
``days`` / ``events`` projection equals the expectation.

Reusable pieces: ``Feed`` (tick collector), ``DaySpec`` (one London day written as ticks), ``build_case`` (history days +
test days) and ``random_walk`` (S-11 style tick series without hand-made expectations).

v0.4 (F2_SPEC_DRAFT section 12): a day counts only when its window ticks fall on at least 50 distinct UTC minutes (A-4), so
``DaySpec`` writes a FILLER tick at 5 s past every minute ``t0 + 1 .. t0 + 59 min`` (``fill``), always between ``lo`` and
``hi`` so the named ticks keep deciding the window min / max and ``B(t)``. ``fill=None`` or a short ``fill`` range makes a
thin day on purpose. The day table rows now carry the rollover instant (A-1); hand-coded rows spell it out.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f2_reference as f2
from vektorix.backtest import f2_windows as w
from vektorix.backtest.data_policy import GapIndex

MIN = 60_000
EUR = f2.Spec(digits=5, contract_size=100_000.0, s_med=7)
GBP = f2.Spec(digits=5, contract_size=100_000.0, s_med=9)
XAU = f2.Spec(digits=3, contract_size=100.0, s_med=163)
BASE = 110_000  # EURUSD-like bid level, points
SPREAD = 8
HIST_RANGE = 200  # window range of the default history days: M20 = 200 points (D = 200 >= 105 = 15 * s_med)
START = date(2016, 5, 2)  # a Monday


def utc(y: int, mo: int, d: int, h: int = 0, mi: int = 0, s: int = 0, ms: int = 0) -> int:
    return int(datetime(y, mo, d, h, mi, s, tzinfo=UTC).timestamp()) * 1000 + ms


class Feed:
    """Tick collector; ``arrays()`` sorts by time and keeps the insertion order of ticks on one instant (stable)."""

    def __init__(self) -> None:
        self._rows: list[tuple[int, int, int]] = []

    def add(self, ts: int, bid: int, spread: int = SPREAD) -> None:
        self._rows.append((ts, bid, spread))

    def arrays(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        ts = np.array([r[0] for r in self._rows], dtype=np.int64)
        bid = np.array([r[1] for r in self._rows], dtype=np.int64)
        spread = np.array([r[2] for r in self._rows], dtype=np.int64)
        order = np.argsort(ts, kind="stable")
        return ts[order], bid[order], bid[order] + spread[order]


@dataclass
class DaySpec:
    """One London day as ticks. Defaults: window range 200, ``r = +200`` (long signal), price stays flat afterwards.

    Ticks written (``t0`` / ``t1`` of the day): ``t0 - pre_ms`` at ``b0`` (``pre_ms`` None: none); ``t0`` at ``b0``
    (``at_t0``); ``t0 + 10 min`` at ``hi``; ``t0 + 20 min`` at ``lo``; ``t1 - 30 s`` at ``b1`` (``last_window_tick``);
    the entry tick at ``t1 + entry_delay_ms`` with ``entry_bid`` (``entry``); ``path`` ticks ``(ms after t1, bid)``;
    the exit tick on ``exit_ms`` with ``exit_bid`` (``exit_tick``). ``window=False`` writes no tick inside the window.
    ``truncate`` writes nothing after the entry tick. ``spread`` is the quote spread of every tick of the day.

    FILLER (v0.4, A-4): ticks at ``t0 + m min + 5 s`` for ``m`` in ``fill = (first, last)`` (inclusive; ``None`` = none) with
    bid ``fill_bid`` (default: the middle of ``lo`` .. ``hi``, which changes neither the window range nor ``B(t)``), so the
    default day has well over 50 distinct minutes with a tick.
    """

    lo: int = BASE
    hi: int = BASE + HIST_RANGE
    b0: int | None = None
    b1: int | None = None
    window: bool = True
    pre_ms: int | None = MIN
    at_t0: bool = True
    last_window_tick: bool = True
    entry: bool = True
    entry_delay_ms: int = 1_000
    entry_bid: int | None = None
    path: tuple[tuple[int, int], ...] = ()
    exit_tick: bool = True
    exit_bid: int | None = None
    truncate: bool = False
    spread: int = SPREAD
    fill: tuple[int, int] | None = (1, 59)
    fill_bid: int | None = None
    hi_spread: int | None = None  # quote spread of the ``hi`` tick at t0 + 10 min (None: ``spread``); a wide one moves a stressed bid


def add_day(feed: Feed, day: w.Day, s: DaySpec) -> None:
    b0 = s.lo if s.b0 is None else s.b0
    b1 = s.hi if s.b1 is None else s.b1
    eb = b1 if s.entry_bid is None else s.entry_bid
    t0, t1 = day.t0_ms, day.t1_ms
    if s.pre_ms is not None:
        feed.add(t0 - s.pre_ms, b0, s.spread)
    if s.window:
        if s.at_t0:
            feed.add(t0, b0, s.spread)
        feed.add(t0 + 10 * MIN, s.hi, s.spread if s.hi_spread is None else s.hi_spread)
        feed.add(t0 + 20 * MIN, s.lo, s.spread)
        if s.last_window_tick:
            feed.add(t1 - 30_000, b1, s.spread)
        if s.fill is not None:
            fb = (s.lo + s.hi) // 2 if s.fill_bid is None else s.fill_bid
            for m in range(s.fill[0], s.fill[1] + 1):
                feed.add(t0 + m * MIN + 5_000, fb, s.spread)
    if s.entry:
        feed.add(t1 + s.entry_delay_ms, eb, s.spread)
    if s.truncate:
        return
    for off, bid in s.path:
        feed.add(t1 + off, bid, s.spread)
    if s.exit_tick:
        feed.add(day.exit_ms, eb if s.exit_bid is None else s.exit_bid, s.spread)


def weekdays(start: date, n: int) -> list[w.Day]:
    """``n`` consecutive London weekdays from ``start`` (a weekday), rows computed by ``f2_windows.make_day``."""
    out: list[w.Day] = []
    d = start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(w.make_day(d))
        d += timedelta(days=1)
    return out


def weekday_before(d: date, n: int) -> date:
    """The weekday ``n`` weekdays before ``d``."""
    while n > 0:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def history(ranges: Sequence[int], base: int = BASE, spread: int = SPREAD, hi_spread: int | None = None) -> list[DaySpec]:
    """History days: window range ``R`` each, ``r = 0`` (never a signal), flat afterwards."""
    return [DaySpec(lo=base, hi=base + r, b0=base, b1=base, spread=spread, hi_spread=hi_spread) for r in ranges]


@dataclass
class Case:
    ts: np.ndarray
    bid: np.ndarray
    ask: np.ndarray
    windows: list[w.Day]

    def run(self, k: float = 1.0, spec: f2.Spec = EUR, **kw: Any) -> f2.Log:
        return f2.run(self.ts, self.bid, self.ask, self.windows, spec, f2.Variant.of(k), **kw)


def build_case(specs: Sequence[DaySpec], days: Sequence[w.Day] | None = None, start: date = START) -> Case:
    table = list(days) if days is not None else weekdays(start, len(specs))
    if len(table) != len(specs):
        raise ValueError("one DaySpec per table day")
    feed = Feed()
    for day, spec in zip(table, specs, strict=True):
        add_day(feed, day, spec)
    ts, bid, ask = feed.arrays()
    return Case(ts, bid, ask, table)


def project(log: f2.Log) -> list[tuple[str, str, str]]:
    return [(e[2], e[3], e[7]) for e in log.events]


def prices(log: f2.Log) -> list[int]:
    return [e[4] for e in log.events if e[2] in ("ENTRY", "EXIT")]


@dataclass
class Scenario:
    name: str
    ts: np.ndarray
    bid: np.ndarray
    ask: np.ndarray
    windows: list[w.Day]
    spec: f2.Spec = EUR
    k: float = 1.0
    in_gap: Callable[[int, int], bool] | None = None
    blocked: np.ndarray | None = None
    trade_from: int = 0
    expected_days: dict[str, tuple[str, str]] = field(default_factory=dict)
    expected_m20: dict[str, float] = field(default_factory=dict)
    expected_events: list[tuple[str, str, str]] = field(default_factory=list)
    expected_prices: list[int] = field(default_factory=list)
    absent_days: list[str] = field(default_factory=list)
    expected_swap_weights: list[int] = field(default_factory=list)  # swap weight of every closed position, when stated
    gap_records: list[dict[str, Any]] = field(default_factory=list)  # catalogue records behind ``in_gap`` (the EA reads a file)

    def run(self) -> f2.Log:
        """BASE / SWAP0 costs WITH the rollover instants, so the swap weight of every closed position is logged (rate 0)."""
        times, weights = cost_model.rollovers(int(self.ts[0]), int(self.ts[-1]))
        costs = cost_model.Costs(cost_model.scenario("BASE", "SWAP0", "EURUSD"), times, weights)
        return f2.run(self.ts, self.bid, self.ask, self.windows, self.spec, f2.Variant.of(self.k),
                      trade_from=self.trade_from, in_gap=self.in_gap, blocked=self.blocked, costs=costs)


ENTRY_L = [("ENTRY", "L", "SIGNAL"), ("EXIT", "L", "TIME_EXIT")]
ENTRY_S = [("ENTRY", "S", "SIGNAL"), ("EXIT", "S", "TIME_EXIT")]
# a default long trade: signal r = +200 on a window of range 200, entry bid 110_200 -> ask 110_208 (the fill), flat
# afterwards, TIME_EXIT at the bid of the 20:45 tick: 110_200
LONG_PRICES = [BASE + 208, BASE + 200]


def _hist20() -> list[DaySpec]:
    return history([HIST_RANGE] * 20)


def _scenario(name: str, case: Case, **kw: Any) -> Scenario:
    return Scenario(name, case.ts, case.bid, case.ask, case.windows, **kw)


def _dated_table(history_end: date, rows: Sequence[w.Day]) -> list[w.Day]:
    """20 history rows ending before ``rows[0]`` followed by the given rows."""
    first = date.fromisoformat(rows[0].day_key)
    return weekdays(weekday_before(first, 20), 20) + list(rows)


def s01_dst_spring() -> Scenario:
    """London 2016-03-27 (Sunday) clocks go forward at 01:00 UTC. Friday 2016-03-25: 08:00-09:00 GMT = 08:00-09:00 UTC
    (offset 0); Monday 2016-03-28: 08:00-09:00 BST = 07:00-08:00 UTC (offset 60). Both days: window range 200, M20 200,
    r = +200 = 1.0 * M20 -> long entry, time exit. Hand-coded UTC rows, NOT taken from ``make_day``."""
    fri = w.Day("2016-03-25", utc(2016, 3, 25, 8), utc(2016, 3, 25, 9), utc(2016, 3, 25, 20, 45), 0, utc(2016, 3, 25, 21))
    mon = w.Day("2016-03-28", utc(2016, 3, 28, 7), utc(2016, 3, 28, 8), utc(2016, 3, 28, 20, 45), 60, utc(2016, 3, 28, 21))
    return _two_day_dst("S-01", fri, mon)


def s02_dst_autumn() -> Scenario:
    """London 2016-10-30 (Sunday) clocks go back at 01:00 UTC. Friday 2016-10-28 (BST): 07:00-08:00 UTC (offset 60);
    Monday 2016-10-31 (GMT): 08:00-09:00 UTC (offset 0)."""
    fri = w.Day("2016-10-28", utc(2016, 10, 28, 7), utc(2016, 10, 28, 8), utc(2016, 10, 28, 20, 45), 60, utc(2016, 10, 28, 21))
    mon = w.Day("2016-10-31", utc(2016, 10, 31, 8), utc(2016, 10, 31, 9), utc(2016, 10, 31, 20, 45), 0, utc(2016, 10, 31, 21))
    return _two_day_dst("S-02", fri, mon)


def _two_day_dst(name: str, fri: w.Day, mon: w.Day) -> Scenario:
    table = _dated_table(date.fromisoformat(fri.day_key), [fri, mon])
    case = build_case([*_hist20(), DaySpec(), DaySpec()], days=table)
    return _scenario(
        name, case,
        expected_days={fri.day_key: ("ENTRY", "SIGNAL"), mon.day_key: ("ENTRY", "SIGNAL")},
        expected_m20={fri.day_key: 200.0, mon.day_key: 200.0},
        expected_events=ENTRY_L * 2, expected_prices=LONG_PRICES * 2,
    )


def s03_dst_mismatch_week(part: str = "spring") -> Scenario:
    """UK and US clocks differ: 2016-03-14..25 (US already on summer time, UK still GMT) and 2016-10-31..11-04 (UK on
    GMT, US still on summer time until 11-06). F2 follows London only: every window is 08:00-09:00 UTC, offset 0."""
    first, n = (date(2016, 3, 14), 10) if part == "spring" else (date(2016, 10, 31), 5)
    table = weekdays(weekday_before(first, 20), 20) + weekdays(first, n)
    case = build_case(_hist20() + [DaySpec() for _ in range(n)], days=table)
    keys = [d.day_key for d in table[20:]]
    return _scenario(
        f"S-03-{part}", case,
        expected_days=dict.fromkeys(keys, ("ENTRY", "SIGNAL")),
        expected_m20=dict.fromkeys(keys, 200.0),
        expected_events=ENTRY_L * n, expected_prices=LONG_PRICES * n,
    )


def s04_warmup() -> Scenario:
    """22 days, every one with r = +200 on a range of 200. The first 20 days have fewer than 20 completed days of history:
    no signal (``WARMUP_M20``, M20 NaN). Days 21 and 22 have M20 = 200 and enter."""
    case = build_case([DaySpec() for _ in range(22)])
    keys = [d.day_key for d in case.windows]
    exp = dict.fromkeys(keys[:20], ("NO_SIGNAL", "WARMUP_M20"))
    exp.update(dict.fromkeys(keys[20:], ("ENTRY", "SIGNAL")))
    return _scenario("S-04", case, expected_days=exp, expected_m20=dict.fromkeys(keys[20:], 200.0),
                     expected_events=ENTRY_L * 2, expected_prices=LONG_PRICES * 2)


def s05_window_holes() -> Scenario:
    """After 20 history days: A) the last tick before t0 is 6 minutes old (B(t0) stale) -> signal cancelled ``late``;
    C) it is exactly 5:00.000 old -> fresh, entry; D) 5:00.001 old -> stale, ``late``; B) a ten minute hole in the middle
    of the window (the default day has 10 minute spacing) with fresh B(t0), B(t1): r and M20 are computed, entry."""
    a = DaySpec(pre_ms=6 * MIN, at_t0=False)
    c = DaySpec(pre_ms=5 * MIN, at_t0=False)
    d = DaySpec(pre_ms=5 * MIN + 1, at_t0=False)
    b = DaySpec()
    case = build_case([*_hist20(), a, c, d, b])
    k = [x.day_key for x in case.windows[20:]]
    return _scenario(
        "S-05", case,
        expected_days={k[0]: ("SKIP", "SKIPPED_BLOCKED:late"), k[1]: ("ENTRY", "SIGNAL"),
                       k[2]: ("SKIP", "SKIPPED_BLOCKED:late"), k[3]: ("ENTRY", "SIGNAL")},
        expected_m20=dict.fromkeys(k, 200.0),
        expected_events=[("SKIP", "L", "SKIPPED_BLOCKED:late"), *ENTRY_L, ("SKIP", "L", "SKIPPED_BLOCKED:late"), *ENTRY_L],
        expected_prices=LONG_PRICES * 2,
    )


def s06_blocking_gaps() -> Scenario:
    """Catalogue gaps against the signal span ``[t0 - 5 min, ts(entry tick)]`` (TQ-5 as changed by v0.4 A-2; the entry tick
    here is at t1 + 2 min or t1 + 1 s). Day G: a SOURCE_GAP from t0 + 20 min to the entry tick (t1 + 2 min), short signal
    (b0 = hi, B(t1) = lo): cancelled ``gap`` (the gap wins over ``late``: the window ticks stop at t0 + 49 min, so B(t1)
    is 11 minutes old; 50 minutes with a tick keep the window from being thin, A-4). Day H: HOLIDAY_CANDIDATE and day I: INSTRUMENT_GAP across the window
    of a normal day: ``gap``. Day R: only a DAILY_BREAK (the planned 21:00 break) and a MICRO_GAP: no effect, entry."""
    g = DaySpec(b0=BASE + 200, last_window_tick=False, entry_delay_ms=2 * MIN, entry_bid=BASE, fill=(1, 49), fill_bid=BASE)
    case = build_case([*_hist20(), g, DaySpec(), DaySpec(), DaySpec()])
    dg, dh, di, dr = case.windows[20:]
    recs: list[dict[str, Any]] = [
        {"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": dg.t0_ms + 20 * MIN, "end_ms": dg.t1_ms + 2 * MIN},
        {"symbol": "EURUSD", "kind": "HOLIDAY_CANDIDATE", "start_ms": dh.t0_ms + 10 * MIN, "end_ms": dh.t0_ms + 20 * MIN},
        {"symbol": "EURUSD", "kind": "INSTRUMENT_GAP", "start_ms": dh.t0_ms + 5 * MIN + di.t0_ms - dh.t0_ms,
         "end_ms": di.t0_ms + 30 * MIN},
        {"symbol": "EURUSD", "kind": "DAILY_BREAK", "start_ms": dr.exit_ms + 14 * MIN, "end_ms": dr.exit_ms + 75 * MIN},
        {"symbol": "EURUSD", "kind": "MICRO_GAP", "start_ms": dr.t0_ms + 10 * MIN, "end_ms": dr.t0_ms + 20 * MIN},
    ]
    gaps = GapIndex(recs, "EURUSD")
    return _scenario(
        "S-06", case, in_gap=gaps.in_gap, gap_records=recs,
        expected_days={dg.day_key: ("SKIP", "SKIPPED_BLOCKED:gap"), dh.day_key: ("SKIP", "SKIPPED_BLOCKED:gap"),
                       di.day_key: ("SKIP", "SKIPPED_BLOCKED:gap"), dr.day_key: ("ENTRY", "SIGNAL")},
        expected_events=[("SKIP", "S", "SKIPPED_BLOCKED:gap"), ("SKIP", "L", "SKIPPED_BLOCKED:gap"), ("SKIP", "L", "SKIPPED_BLOCKED:gap"), *ENTRY_L],
        expected_prices=LONG_PRICES,
    )


def s07_holiday() -> Scenario:
    """Monday 2016-05-09 is a HOLIDAY_CLOSURE day (market closed 2016-05-06 21:00 .. 2016-05-10 00:00:01 UTC for the
    instrument): it is not in the table, has no ticks, and is no row of ``days``. 22 weekdays minus the holiday leave 21
    table days: the 21st (2016-06-01, first day with 20 completed days) enters."""
    closure = [(utc(2016, 5, 6, 21), utc(2016, 5, 10, 0, 0, 1))]
    all_days = weekdays(START, 22)
    table = [d for d in all_days if not w.covered_by_closure(d, closure)]
    assert len(table) == 21 and "2016-05-09" not in [d.day_key for d in table]
    case = build_case([DaySpec() for _ in table], days=table)
    keys = [d.day_key for d in table]
    exp = dict.fromkeys(keys[:20], ("NO_SIGNAL", "WARMUP_M20"))
    exp[keys[20]] = ("ENTRY", "SIGNAL")
    return _scenario("S-07", case, expected_days=exp, expected_m20={keys[20]: 200.0},
                     expected_events=ENTRY_L, expected_prices=LONG_PRICES, absent_days=["2016-05-09"])


def s08_stop_gap(side: str = "L") -> Scenario:
    """Entry, then a two minute silence and a tick far beyond the stop. Long: fill = ask 110_208, stop = 110_008; ticks
    at t1 + 60 min (bid 110_100) and t1 + 62 min (bid 109_700): the exit is the tick bid 109_700 (SS-38), reason SL.
    Short (r = -200): fill = bid 110_000, stop = 110_200; ticks bid 110_100 (ask 110_108) then bid 110_592 (ask
    110_600): exit at the ask 110_600."""
    if side == "L":
        spec = DaySpec(path=((60 * MIN, BASE + 100), (62 * MIN, BASE - 300)), exit_bid=BASE - 300)
        ev, px = [("ENTRY", "L", "SIGNAL"), ("EXIT", "L", "SL")], [BASE + 208, BASE - 300]
    else:
        spec = DaySpec(b0=BASE + 200, b1=BASE, entry_bid=BASE, path=((60 * MIN, BASE + 100), (62 * MIN, BASE + 592)),
                       exit_bid=BASE + 592)
        ev, px = [("ENTRY", "S", "SIGNAL"), ("EXIT", "S", "SL")], [BASE, BASE + 600]
    case = build_case([*_hist20(), spec])
    key = case.windows[20].day_key
    return _scenario(f"S-08-{side}", case, expected_days={key: ("ENTRY", "SIGNAL")}, expected_events=ev, expected_prices=px)


def s09_same_millisecond() -> Scenario:
    """Several ticks on one instant (second-resolution 2016 data). t0 carries two ticks (bid 110_150, then 110_000):
    B(t0) is the LAST one, 110_000, and both are in the window. t1 (a whole second) carries 110_100, then 110_200: B(t1)
    is the last one, 110_200, and they are outside the window [t0, t1). The entry tick is the FIRST tick after t1: of the
    two ticks at t1 + 1 s (bid 110_190, then 110_300) the first, ask 110_198. Window bids: 110_150, 110_000, 110_200,
    110_050, 110_060 (plus one filler tick of 110_100 on each of the minutes 1..59, v0.4) -> min 110_000, max 110_200, range 200; r = +200 = M20: long, TIME_EXIT at bid 110_250."""
    hist = build_case(_hist20())
    table = weekdays(START, 21)
    day = table[20]
    feed = Feed()
    for d, s in zip(table[:20], _hist20(), strict=True):
        add_day(feed, d, s)
    t0, t1 = day.t0_ms, day.t1_ms
    for ts, bid in [(t0 - MIN, 110_000), (t0, 110_150), (t0, 110_000), (t0 + 10 * MIN, 110_200), (t0 + 20 * MIN, 110_050),
                    (t1 - 30_000, 110_060), (t1, 110_100), (t1, 110_200), (t1 + 1_000, 110_190), (t1 + 1_000, 110_300),
                    (day.exit_ms, 110_250)]:
        feed.add(ts, bid)
    for m in range(1, 60):  # v0.4 A-4: a filler tick every minute (inside min .. max, so the five window bids still decide)
        feed.add(t0 + m * MIN + 5_000, 110_100)
    ts_a, bid_a, ask_a = feed.arrays()
    del hist
    return Scenario("S-09", ts_a, bid_a, ask_a, table,
                    expected_days={day.day_key: ("ENTRY", "SIGNAL")}, expected_m20={day.day_key: 200.0},
                    expected_events=ENTRY_L, expected_prices=[110_198, 110_250])


def at_utc(day: w.Day, h: int, m: int = 0, s: int = 0, ms: int = 0) -> int:
    """Milliseconds after the day's ``t1`` of the UTC wall time ``h:m:s.ms`` on the day's own date (for ``DaySpec.path``)."""
    d = date.fromisoformat(day.day_key)
    return utc(d.year, d.month, d.day, h, m, s, ms) - day.t1_ms


def v01_late_time_exit() -> Scenario:
    """v0.4 A-1, time exit. Summer (rollover 21:00:00.000 UTC), 2016-05-30 .. 06-02, four long trades (r = +200, fill 110_208).
    The ticks stop at 20:40 and come back: A) at 21:30 -> DATA_DEFECT at bid 110_210; B) exactly at 21:00:00.000 -> ``DATA_DEFECT``
    (the label is ``ts >= rollover_ms``, the same instant the swap model counts: ``r <= close``);
    C) 21:00:00.001 -> DATA_DEFECT at 110_206; D) the usual 20:45 tick -> TIME_EXIT at 110_200. Swap weights 1, 1, 3 (the
    Wednesday), 0."""
    table = weekdays(START, 24)
    a, b, c, d = table[20:]
    specs = [*_hist20(),
             DaySpec(exit_tick=False, path=((at_utc(a, 20, 40), BASE + 200), (at_utc(a, 21, 30), BASE + 210))),
             DaySpec(exit_tick=False, path=((at_utc(b, 20, 40), BASE + 200), (at_utc(b, 21, 0), BASE + 205))),
             DaySpec(exit_tick=False, path=((at_utc(c, 20, 40), BASE + 200), (at_utc(c, 21, 0, 0, 1), BASE + 206))),
             DaySpec()]
    case = build_case(specs, days=table)
    ev = [("ENTRY", "L", "SIGNAL")]
    return _scenario(
        "V-01", case,
        expected_days=dict.fromkeys([a.day_key, b.day_key, c.day_key, d.day_key], ("ENTRY", "SIGNAL")),
        expected_events=[*ev, ("EXIT", "L", "DATA_DEFECT"), *ev, ("EXIT", "L", "DATA_DEFECT"), *ev, ("EXIT", "L", "DATA_DEFECT"),
                         *ev, ("EXIT", "L", "TIME_EXIT")],
        expected_prices=[BASE + 208, BASE + 210, BASE + 208, BASE + 205, BASE + 208, BASE + 206, BASE + 208, BASE + 200],
        expected_swap_weights=[1, 1, 3, 0])


def v06_rollover_boundary() -> Scenario:
    """v0.4 A-1 boundary (``ts >= rollover_ms``). Summer rollover 21:00:00.000 UTC. Day 1 (Mon 2016-05-30): the exit tick is at
    20:59:59.999 -> ``TIME_EXIT``, swap weight 0. Day 2 (Tue): exactly 21:00:00.000 -> ``DATA_DEFECT``, swap weight 1 (the
    swap model counts a close at the rollover instant, so every flagged exit pays swap and no swap goes unflagged)."""
    table = weekdays(START, 22)
    a, b = table[20:]
    specs = [*_hist20(),
             DaySpec(exit_tick=False, path=((at_utc(a, 20, 40), BASE + 200), (at_utc(a, 20, 59, 59, 999), BASE + 205))),
             DaySpec(exit_tick=False, path=((at_utc(b, 20, 40), BASE + 200), (at_utc(b, 21, 0), BASE + 206)))]
    case = build_case(specs, days=table)
    ev = [("ENTRY", "L", "SIGNAL")]
    return _scenario(
        "V-06", case, expected_days=dict.fromkeys([a.day_key, b.day_key], ("ENTRY", "SIGNAL")),
        expected_events=[*ev, ("EXIT", "L", "TIME_EXIT"), *ev, ("EXIT", "L", "DATA_DEFECT")],
        expected_prices=[BASE + 208, BASE + 205, BASE + 208, BASE + 206], expected_swap_weights=[0, 1])


def v02_friday_to_sunday_stop() -> Scenario:
    """v0.4 A-1, stop. Friday 2016-06-03 (summer): long, fill 110_208, stop 110_008. The ticks stop at 20:40 and the next
    one is Sunday 21:00 UTC at bid 109_700 (a gap through the stop): the stop fills at that tick's price, the reason is
    ``SL_DATA_DEFECT`` (v0.3: ``SL``). One swap rollover (the Friday one) is crossed. Monday 06-06: a normal trade follows."""
    table = weekdays(date(2016, 5, 6), 22)  # a Friday: index 20 is again a Friday
    fri, mon = table[20], table[21]
    assert date.fromisoformat(fri.day_key).weekday() == 4 and date.fromisoformat(mon.day_key).weekday() == 0
    sunday = utc(2016, 6, 5, 21) - fri.t1_ms
    specs = [*_hist20(), DaySpec(exit_tick=False, path=((at_utc(fri, 20, 40), BASE + 200), (sunday, BASE - 300))), DaySpec()]
    case = build_case(specs, days=table)
    ev = [("ENTRY", "L", "SIGNAL")]
    return _scenario(
        "V-02", case, expected_days={fri.day_key: ("ENTRY", "SIGNAL"), mon.day_key: ("ENTRY", "SIGNAL")},
        expected_events=[*ev, ("EXIT", "L", "SL_DATA_DEFECT"), *ev, ("EXIT", "L", "TIME_EXIT")],
        expected_prices=[BASE + 208, BASE - 300, BASE + 208, BASE + 200], expected_swap_weights=[1, 0])


def v03_gap_after_the_entry() -> Scenario:
    """v0.4 A-2: the gap test reads ``[t0 - 5 min, ts(entry tick)]`` only. The entry tick of each day is at t1 + 1 s unless
    stated. Day 1: SOURCE_GAP starting 3 minutes AFTER the entry -> ENTRY (v0.3: gap). Day 2: starting 1 ms before the entry
    tick -> gap. Day 3: starting exactly AT the entry tick (the last tick before the gap is the entry tick) -> ENTRY. Day 4:
    the entry tick comes 7 minutes after t1 (``late``): the span is ``[t0 - 5 min, t1 + 5 min]`` and a gap at t1 + 3 min
    blocks (gap wins over late)."""
    table = weekdays(START, 24)
    d1, d2, d3, d4 = table[20:]
    e = 1_000
    recs = [
        {"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": d1.t1_ms + e + 3 * MIN, "end_ms": d1.t1_ms + e + 30 * MIN},
        {"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": d2.t1_ms + e - 1, "end_ms": d2.t1_ms + e + 9 * MIN},
        {"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": d3.t1_ms + e, "end_ms": d3.t1_ms + e + 9 * MIN},
        {"symbol": "EURUSD", "kind": "INSTRUMENT_GAP", "start_ms": d4.t1_ms + 3 * MIN, "end_ms": d4.t1_ms + 4 * MIN},
    ]
    case = build_case([*_hist20(), DaySpec(), DaySpec(), DaySpec(), DaySpec(entry_delay_ms=7 * MIN)], days=table)
    return _scenario(
        "V-03", case, in_gap=GapIndex(recs, "EURUSD").in_gap, gap_records=recs,
        expected_days={d1.day_key: ("ENTRY", "SIGNAL"), d2.day_key: ("SKIP", "SKIPPED_BLOCKED:gap"),
                       d3.day_key: ("ENTRY", "SIGNAL"), d4.day_key: ("SKIP", "SKIPPED_BLOCKED:gap")},
        expected_events=[*ENTRY_L, ("SKIP", "L", "SKIPPED_BLOCKED:gap"), *ENTRY_L, ("SKIP", "L", "SKIPPED_BLOCKED:gap")],
        expected_prices=LONG_PRICES * 2)


def v04_thin_windows() -> Scenario:
    """v0.4 A-4. 10 normal days (range 200), 10 THIN days (ticks on 42 distinct minutes only, range 400, r = 0), 10 normal
    days, then a day on exactly 49 distinct minutes with a long signal (r = +200 = M20) and a day on exactly 50. The 10 thin
    days are ``THIN_WINDOW`` and do not enter the history, so the next 10 normal days still warm up (v0.3: M20 was a median of
    200s and 400s from the 21st day on); the 49 minute day gives no signal; the 50 minute day (M20 = 200) enters."""
    case = build_case([*history([200] * 10), *[DaySpec(lo=BASE, hi=BASE + 400, b0=BASE, b1=BASE, fill=(1, 40)) for _ in range(10)],
                       *history([200] * 10), DaySpec(fill=(1, 47)), DaySpec(fill=(1, 48))])
    keys = [d.day_key for d in case.windows]
    exp = dict.fromkeys(keys[:10], ("NO_SIGNAL", "WARMUP_M20"))
    exp.update(dict.fromkeys(keys[10:20], ("NO_SIGNAL", "THIN_WINDOW")))
    exp.update(dict.fromkeys(keys[20:30], ("NO_SIGNAL", "WARMUP_M20")))
    exp[keys[30]] = ("NO_SIGNAL", "THIN_WINDOW")
    exp[keys[31]] = ("ENTRY", "SIGNAL")
    return _scenario("V-04", case, expected_days=exp, expected_m20={keys[30]: 200.0, keys[31]: 200.0},
                     expected_events=ENTRY_L, expected_prices=LONG_PRICES)


def v05_signal_on_the_raw_bid() -> Scenario:
    """v0.4 A-3. Every history day has its ``hi`` tick quoted with a 40 point spread, so a x1.5 stress lowers that bid by 10
    points: the stressed window range is 192 (the lo tick loses 2 points), the raw one 200. Day A: r = +195 (below k * M20 = 200 on
    the raw bid, but above 192 on the stressed one). Day B: r = +200. Run raw (this fixture): A ``BELOW_K``, B enters, M20 = 200. A stressed view
    must make the same decisions; the harness runs it with V2S1 against the EA."""
    case = build_case([*history([200] * 20, hi_spread=40), DaySpec(b1=BASE + 195, entry_bid=BASE + 200), DaySpec()])
    a, b = case.windows[20:]
    return _scenario("V-05", case, expected_days={a.day_key: ("NO_SIGNAL", "BELOW_K"), b.day_key: ("ENTRY", "SIGNAL")},
                     expected_m20={a.day_key: 200.0, b.day_key: 200.0}, expected_events=ENTRY_L, expected_prices=LONG_PRICES)


def random_walk(seed: int, days: int = 70, spec: f2.Spec = EUR, k: float = 1.0, base: int = BASE, step: int = 20,
                spread: int = SPREAD, start: date = START) -> Scenario:
    """S-11: a tick every 20 s between 06:00 and 21:00 UTC on every weekday, bid a random walk of integer steps in
    ``[-step, step]``. No hand-made expectations: engines are compared with each other."""
    rng = np.random.default_rng(seed)
    table = weekdays(start, days)
    ts_parts: list[np.ndarray] = []
    for d in table:
        day0 = d.exit_ms - (20 * 60 + 45) * MIN
        ts_parts.append(day0 + 6 * 60 * MIN + np.arange(0, 15 * 60 * MIN, 20_000, dtype=np.int64))
    ts = np.concatenate(ts_parts)
    bid = base + np.cumsum(rng.integers(-step, step + 1, len(ts))).astype(np.int64)
    return Scenario(f"S-11-{seed}", ts, bid, bid + spread, table, spec=spec, k=k)


ALL: dict[str, Callable[[], Scenario]] = {
    "S-01": s01_dst_spring, "S-02": s02_dst_autumn, "S-03-spring": lambda: s03_dst_mismatch_week("spring"),
    "S-03-autumn": lambda: s03_dst_mismatch_week("autumn"), "S-04": s04_warmup, "S-05": s05_window_holes,
    "S-06": s06_blocking_gaps, "S-07": s07_holiday, "S-08-L": lambda: s08_stop_gap("L"), "S-08-S": lambda: s08_stop_gap("S"),
    "S-09": s09_same_millisecond, "V-01": v01_late_time_exit, "V-02": v02_friday_to_sunday_stop, "V-03": v03_gap_after_the_entry,
    "V-04": v04_thin_windows, "V-05": v05_signal_on_the_raw_bid, "V-06": v06_rollover_boundary,
}
