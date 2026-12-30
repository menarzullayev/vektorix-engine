"""Synthetic F4 scenarios (in-week trend closed on Friday, D-106) for the three-engine parity harness.

Every builder returns a ``Scenario``: RAW ticks (the harness stresses them for a V2 cost view), the F2 day table
(``f2_windows.Day`` rows of the symbol), the engine inputs that are not ticks and the EXPECTED ``days`` decisions worked
out by hand (``expected_days``: day_key -> (decision, reason)).

Geometry (EURUSD scale, points): every D1 bar (previous rollover, rollover] has four ticks: the reopen tick
(``reopen_offset`` after the previous rollover, default 2 minutes, at the previous close), a high (``close + hr``) 6 hours
and a low (``close - hr``) 4 hours before the rollover, and the close tick one minute before it (``hr = 50`` default, so
``TR = 100``, ``ATR = 100``, ``D = 200``, above the L3 floor of 105). The bar of day ``i`` closes on ``closes[i]``. ``N = 10``:
bars 0..19 are ``WARMUP_BARS`` (``max(N, 20) + 1 = 21`` closes are needed), bar 20 is the first that can signal. Entries
happen on the first tick at or after the reopen, exits on the first tick at or after the Friday exit (20:45 UTC summer, the
close tick of Friday is at 20:59).

``SKIPPED_BEYOND_LEVEL`` has no scenario: the stop is ``D >= 15 * s_med`` points from the fill, which the entry tick's own
bid or ask cannot already be beyond.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import numpy as np

from vektorix.backtest import f2_windows as w
from vektorix.backtest import f4_reference as f4
from vektorix.backtest.data_policy import GapIndex

MIN = 60_000
HOUR = 3_600_000
BASE = 110_000
GOLD_BASE = 1_250_000
SPREAD = 10
EUR = f4.make_spec(5, 100_000.0, 7, "EURUSD")
XAU = f4.make_spec(3, 100.0, 163, "XAUUSD")
START = date(2016, 5, 2)  # a Monday


@dataclass
class Scenario:
    name: str
    ts: np.ndarray
    bid: np.ndarray
    ask: np.ndarray
    windows: list[w.Day]
    spec: f4.Spec = EUR
    n: int = 10
    in_gap: Callable[[int, int], bool] | None = None
    gap_records: list[dict[str, Any]] = field(default_factory=list)
    blocked: np.ndarray | None = None
    trade_from: int = 0
    expected_days: dict[str, tuple[str, str]] = field(default_factory=dict)

    @property
    def symbol(self) -> str:
        return str(getattr(self.spec, "symbol"))  # noqa: B009

    def run(self) -> f4.Log:
        return f4.run(self.ts, self.bid, self.ask, self.windows, self.spec, f4.Variant.of(self.n), trade_from=self.trade_from,
                      in_gap=self.in_gap, blocked=self.blocked)


def table(start: date, n: int, symbol: str = "EURUSD") -> list[w.Day]:
    out: list[w.Day] = []
    d = start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(w.make_day(d, symbol))
        d += timedelta(days=1)
    return out


def bars(days: Sequence[w.Day], closes: Sequence[int], *, extra: dict[int, list[tuple[int, int]]] | None = None, hr: int = 50,
         reopen_offset: int | dict[int, int] = 2 * MIN, spread: int = SPREAD, skip: Sequence[int] = (), base: int = BASE,
         pre_reopen: int | None = None, stop_after: int | None = None, exit_tick: bool = True,
         exit_shift: dict[int, int] | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Ticks of the bars. ``skip``: bars without any tick (NO_BAR). ``pre_reopen``: one more tick that long after the previous
    rollover (gold: inside the daily break). ``stop_after``: no tick of a bar after that index. ``exit_tick``: a tick exactly at
    the exit instant of every bar (so a Friday exit is on time; without it the close tick, 14 minutes later, is the exit tick);
    ``exit_shift[i]``: that tick of bar ``i`` comes that many ms later."""
    rows: list[tuple[int, int]] = []
    prev = closes[0]
    for i, (d, c) in enumerate(zip(days, closes, strict=True)):
        if stop_after is not None and i > stop_after:
            break
        start = days[i - 1].rollover_ms if i else d.rollover_ms - 20 * HOUR
        if i not in skip:
            off = reopen_offset.get(i, 2 * MIN) if isinstance(reopen_offset, dict) else reopen_offset
            if pre_reopen is not None and i:
                rows.append((start + pre_reopen, prev))
            rows += [(start + off, prev),
                     (d.rollover_ms - 6 * HOUR, c + hr), (d.rollover_ms - 4 * HOUR, c - hr), (d.rollover_ms - MIN, c)]
            if exit_tick:
                rows.append((d.exit_ms + (exit_shift or {}).get(i, 0), c))
            rows += (extra or {}).get(i, [])
        prev = c
    rows.sort()
    ts = np.array([t for t, _ in rows], dtype=np.int64)
    bid = np.array([b for _, b in rows], dtype=np.int64)
    return ts, bid, bid + spread


def uptrend(n: int, base: int = BASE, step: int = 40) -> list[int]:
    return [base + step * i for i in range(n)]


def make(name: str, days: Sequence[w.Day], closes: Sequence[int], *, n: int = 10, spec: f4.Spec = EUR,
         expect: dict[int, tuple[str, str]] | None = None, drop: Sequence[int] = (), **kw: Any) -> Scenario:
    """``drop``: table rows removed AFTER the ticks were built (the catalogue closed that day: no row, ticks stay)."""
    ts, bid, ask = bars(days, closes, **kw)
    exp = {days[i].day_key: v for i, v in (expect or {}).items()}
    table_ = [d for i, d in enumerate(days) if i not in drop]
    return Scenario(name, ts, bid, ask, table_, spec=spec, n=n, expected_days=exp)


ENTRY = ("ENTRY", "SIGNAL")
IN_POS = ("NO_SIGNAL", "IN_POSITION")


def h01_trend(n: int = 10) -> Scenario:
    """A steady rise: long entries on Monday..Wednesday closes, left on the Friday exit tick; Thursday / Friday bars are
    NOT_ENTRY_DAY when flat; bars 0..N-1 (at least 20) WARMUP_BARS. d20 Monday ENTRY, d21..d23 IN_POSITION; on Friday the position has already left on the 20:59 close tick, so the bar is NOT_ENTRY_DAY."""
    count = 30 if n < 60 else 75
    days = table(START, count)
    first = max(n, 20)  # first bar that can signal
    expect = {first: ENTRY, first + 1: IN_POS, first + 2: IN_POS, first + 3: IN_POS, first + 4: ("NO_SIGNAL", "NOT_ENTRY_DAY"), first - 1: ("NO_SIGNAL", "WARMUP_BARS")}
    return make("H-01" if n == 10 else f"H-01-N{n}", days, uptrend(count), n=n, expect=expect)


def h02_signal_exit() -> Scenario:
    """A slow rise (R = +50 over 10 bars), a long on Monday d20; Tuesday's close drops 100: R < 0, the stop (2 x ATR) is not
    reached: SIGNAL_EXIT at the first tick after the reopen and no reversal on that bar (IN_POSITION); Wednesday's bar enters
    a short."""
    days = table(START, 30)
    closes = [BASE + 5 * i for i in range(21)] + [BASE + 5 * 20 - 100] * 9
    return make("H-02", days, closes, expect={20: ENTRY, 21: IN_POS, 22: ENTRY})


def h03_stops() -> Scenario:
    """A crash tick (bid 5000 under) inside the bar of d21 while the long of d20 is open: SL filled at that tick's price (a
    long stop fills at the bid). A second crash on d27 sits behind a blocking gap right before the tick: still a plain SL (D-109:
    a stop through a gap is an execution risk, never relabelled)."""
    days = table(START, 32)
    closes = uptrend(32)
    crash1 = days[21].rollover_ms - 5 * HOUR
    crash2 = days[27].rollover_ms - 5 * HOUR
    sc = make("H-03", days, closes, extra={21: [(crash1, BASE - 5000)], 27: [(crash2, BASE - 5000)]})
    recs = [{"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": crash2 - 30 * MIN, "end_ms": crash2 - 10 * MIN}]
    sc.gap_records = recs
    sc.in_gap = GapIndex(recs, "EURUSD").in_gap
    return sc


def h04_late_reopen() -> Scenario:
    """The first tick after every close comes 6 minutes late (> 5): every entry is SKIPPED_BLOCKED:late."""
    days = table(START, 30)
    exp = {20: ("SKIP", "SKIPPED_BLOCKED:late"), 21: ("SKIP", "SKIPPED_BLOCKED:late")}
    return make("H-04", days, uptrend(30), reopen_offset=6 * MIN, expect=exp)


def h05_gap_block() -> Scenario:
    """A SOURCE_GAP across the close of d20 and its entry tick: the signal is blocked (gap beats everything after it); d21
    enters normally. A DAILY_BREAK across d22's close does not block."""
    days = table(START, 30)
    r20, r22 = days[20].rollover_ms, days[22].rollover_ms
    sc = make("H-05", days, uptrend(30), expect={20: ("SKIP", "SKIPPED_BLOCKED:gap"), 21: ENTRY})
    recs = [{"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": r20 - 60_000, "end_ms": r20 + 60_000},
            {"symbol": "EURUSD", "kind": "DAILY_BREAK", "start_ms": r22 - 60_000, "end_ms": r22 + 60_000}]
    sc.gap_records = recs
    sc.in_gap = GapIndex(recs, "EURUSD").in_gap
    return sc


def h06_holiday_week() -> Scenario:
    """Monday 2018-12-24: 25 December falls between the entry date and Friday: SKIPPED_HOLIDAY_WEEK (the day table is
    synthetic, the date is not a tier-B month)."""
    days = table(date(2018, 11, 26), 26)
    return make("H-06", days, uptrend(26), expect={20: ("SKIP", "SKIPPED_HOLIDAY_WEEK")})


def h07_gold() -> Scenario:
    """Gold waits for the end of the daily break (18:02 New York = rollover + 62 min): the signal is decided at the first tick
    after the rollover (a tick inside the break, 10 minutes after it, at the previous close) and the entry executes on the
    reopen tick 64 minutes after it."""
    days = table(START, 30, "XAUUSD")
    closes = uptrend(30, GOLD_BASE, 400)
    sc = make("H-07", days, closes, spec=XAU, hr=3000, spread=160, base=GOLD_BASE, reopen_offset=64 * MIN, pre_reopen=10 * MIN,
              expect={20: ENTRY, 21: IN_POS})
    return sc


def h08_data_defects() -> Scenario:
    """Lateness alone decides the label (D-109, M-3). Without a tick at the exit instant the Friday close tick (20:59 UTC) is
    14 minutes late: the weekly time exit is DATA_DEFECT. d21 (Tuesday): an opposite signal whose first tick after the
    close comes 8 minutes late exits late: DATA_DEFECT."""
    days = table(START, 36)
    closes = [BASE + 5 * i for i in range(21)] + [BASE + 5 * 20 - 100] * 15
    off = dict.fromkeys(range(21, 24), 8 * MIN)  # the first tick after the d20, d21, d22 closes comes 8 minutes late
    return make("H-08", days, closes, reopen_offset=off, exit_tick=False)


def h17_lateness_boundary() -> Scenario:
    """The weekly exit tick of the first Friday is exactly 5:00.000 after the exit instant (TIME_EXIT), that of the second
    Friday 5:00.001 after it (DATA_DEFECT); no catalogue gaps anywhere."""
    days = table(START, 36)
    fri = [i for i, d in enumerate(days) if date.fromisoformat(d.day_key).weekday() == 4]
    return make("H-17", days, uptrend(36), exit_shift={fri[4]: 300_000, fri[5]: 300_001})


def h18_calendar_exit() -> Scenario:
    """The catalogue closed the Friday of the entry week (no table row for it): the weekly exit is still that Friday's calendar
    exit, not Thursday's (D-109, M-2)."""
    days = table(START, 30)
    fri = [i for i, d in enumerate(days) if date.fromisoformat(d.day_key).weekday() == 4]
    return make("H-18", days, uptrend(30), drop=[fri[4]], expect={20: ENTRY})


def h09_ends() -> Scenario:
    """The data ends right after the close tick of d20: the bar closes at the end of the data and the entry has no tick:
    LAST_TICK."""
    days = table(START, 25)
    return make("H-09", days, uptrend(25), stop_after=20, expect={20: ("SKIP", "LAST_TICK")})


def h10_last_tick_candidate() -> Scenario:
    """The entry candidate IS the last tick (the only tick after d20's close): LAST_TICK."""
    days = table(START, 25)
    ts, bid, _ = bars(days, uptrend(25), stop_after=20)
    ts = np.append(ts, np.array([days[20].rollover_ms + 2 * MIN], dtype=np.int64))
    bid = np.append(bid, np.array([BASE + 40 * 20], dtype=np.int64))
    return Scenario("H-10", ts, bid, bid + SPREAD, days, expected_days={days[20].day_key: ("SKIP", "LAST_TICK")})


def h11_end_of_test() -> Scenario:
    """The long of d20 is open when the data ends on the Monday-evening entry plus 10 minutes (no tick at or after the Friday
    exit): END_OF_TEST on the last tick. The table goes on: d22..d24 have no tick (NO_BAR)."""
    days = table(START, 25)
    entry = days[20].rollover_ms + 2 * MIN
    sc = make("H-11", days, uptrend(25), stop_after=20, extra={20: [(entry, BASE + 800), (entry + 8 * MIN, BASE + 840)]}, expect={20: ENTRY})
    for i in range(22, 25):
        sc.expected_days[days[i].day_key] = ("NO_SIGNAL", "NO_BAR")
    return sc


def h12_monday_table_end() -> Scenario:
    """The table ends on the Monday of the entry. The weekly exit is the CALENDAR Friday (D-109): the two ticks after the entry
    are not near it, so the position runs to the last tick: END_OF_TEST."""
    days = table(START, 21)
    r = days[20].rollover_ms
    return make("H-12", days, uptrend(21), extra={20: [(r + 2 * MIN, BASE + 900), (r + 10 * MIN, BASE + 950)]}, expect={20: ENTRY})


def h13_flat_and_holes() -> Scenario:
    """Flat closes: R = 0 (R_ZERO) on Monday..Wednesday after the warm-up, NOT_ENTRY_DAY on Thursday / Friday; a bar without a
    tick (d5) is NO_BAR and is not counted, so the warm-up ends one bar later."""
    days = table(START, 32)
    exp = {5: ("NO_SIGNAL", "NO_BAR"), 20: ("NO_SIGNAL", "WARMUP_BARS"), 21: ("NO_SIGNAL", "R_ZERO"), 24: ("NO_SIGNAL", "NOT_ENTRY_DAY")}
    return make("H-13", days, [BASE] * 32, skip=(5,), expect=exp)


def h14_small_and_big_atr(big: bool = False) -> Scenario:
    """A small true range (hr = 20, TR = 40, D = 80 < 105): SKIPPED_COST; with ``big`` a huge one (hr = 3000: D ~ 12000 points,
    below one lot step): SKIPPED_SIZE."""
    days = table(START, 30)
    if big:
        return make("H-14-BIG", days, uptrend(30), hr=3000, expect={20: ("SKIP", "SKIPPED_SIZE")})
    return make("H-14", days, uptrend(30, step=10), hr=20, expect={20: ("SKIP", "SKIPPED_COST")})


def h15_policy() -> Scenario:
    """Data policy codes on the entry tick: P2 refuses d20's entry, P1 d21's: the signal is dropped; d22 enters."""
    days = table(START, 30)
    sc = make("H-15", days, uptrend(30), expect={20: ("SKIP", "SKIPPED_BLOCKED:P2"), 21: ("SKIP", "SKIPPED_BLOCKED:P1"), 22: ENTRY})
    blocked = np.zeros(len(sc.ts), dtype=np.uint8)
    for i, code in ((20, 2), (21, 1)):
        blocked[int(np.flatnonzero(sc.ts == days[i].rollover_ms + 2 * MIN)[0])] = code
    sc.blocked = blocked
    return sc


def h16_warmup_data() -> Scenario:
    """Entries before ``trade_from`` (the test month starts at d21's reopen tick) are WARMUP_DATA."""
    days = table(START, 30)
    sc = make("H-16", days, uptrend(30), expect={20: ("SKIP", "WARMUP_DATA"), 21: ENTRY})
    sc.trade_from = int(np.flatnonzero(sc.ts == days[20].rollover_ms + 2 * MIN)[0]) + 1
    return sc


def random_walk(seed: int, days: int = 90, n: int = 10, spec: f4.Spec = EUR, base: int = BASE, step: int = 15,
                spread: int = SPREAD, start: date = START, tick_min: int = 2) -> Scenario:
    """A tick every ``tick_min`` minutes from Sunday 22:00 UTC to Friday 21:00 UTC (a weekend without ticks), random walk bid:
    no hand-made expectations."""
    rng = np.random.default_rng(seed)
    symbol = str(getattr(spec, "symbol"))  # noqa: B009
    table_ = table(start, days, symbol)
    t_start = table_[0].rollover_ms - 24 * HOUR
    t_end = table_[-1].rollover_ms + 2 * HOUR
    grid = np.arange(t_start, t_end, tick_min * MIN, dtype=np.int64)
    wd = ((grid // 86_400_000) + 3) % 7  # 0 = Monday (1970-01-01 was a Thursday)
    hour = (grid // HOUR) % 24
    keep = ~((wd == 5) | ((wd == 4) & (hour >= 21)) | ((wd == 6) & (hour < 22)))
    ts = grid[keep]
    bid = base + np.cumsum(rng.integers(-step, step + 1, len(ts))).astype(np.int64)
    return Scenario(f"H-RW-{seed}", ts, bid, bid + spread, table_, spec=spec, n=n)


ALL: dict[str, Callable[[], Scenario]] = {
    "H-01": h01_trend, "H-01-N20": lambda: h01_trend(20), "H-01-N60": lambda: h01_trend(60), "H-02": h02_signal_exit,
    "H-03": h03_stops, "H-04": h04_late_reopen, "H-05": h05_gap_block, "H-06": h06_holiday_week, "H-07": h07_gold,
    "H-08": h08_data_defects, "H-09": h09_ends, "H-10": h10_last_tick_candidate, "H-11": h11_end_of_test,
    "H-12": h12_monday_table_end, "H-17": h17_lateness_boundary, "H-18": h18_calendar_exit, "H-13": h13_flat_and_holes, "H-14": h14_small_and_big_atr,
    "H-14-BIG": lambda: h14_small_and_big_atr(True), "H-15": h15_policy, "H-16": h16_warmup_data,
}
