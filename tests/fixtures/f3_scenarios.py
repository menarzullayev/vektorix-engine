"""Synthetic F3 scenarios (session overreaction reversal, D-106) for the three-engine parity harness.

Every builder returns a ``Scenario``: RAW ticks (the harness stresses them for a V2 cost view), the F2 day table
(``f2_windows.Day`` rows), the engine inputs that are not ticks and the EXPECTED ``days`` decisions worked out by hand
(``expected_days``: day_key -> (decision, reason)).

Geometry (EURUSD scale, points): 20 WARM days (a quiet session: one tick a minute for 360 minutes alternating ``BASE`` /
``BASE + rng``, ``rng = 300``) give ``M20s = 300``; the trade days that follow carry only an open tick (``t0 - open_age``,
bid ``BASE`` = O) and a ``path`` of ``(ms after t0, bid)`` ticks, fewer than 300 distinct minutes, so they never enter the
history and ``M20s`` stays 300. Spread 10, ``s_med`` 7. For ``m = 1``: trigger distance 300, ``D = (300 + 1) // 2 = 150``;
``m = 3/2``: 450 and 225; ``m = 2``: 600 and 300. A short fills at the bid, a long at the ask (bid + 10); the target is O.

``SKIPPED_BEYOND_LEVEL`` has no scenario: with ``D >= 15 * s_med`` and a trigger distance of at least ``D`` points neither
the stop nor the target can already be reached on the trigger tick (``SKIPPED_COST`` would come first).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction
from typing import Any

import numpy as np

from vektorix.backtest import f2_windows as w
from vektorix.backtest import f3_reference as f3
from vektorix.backtest.data_policy import GapIndex

MIN = 60_000
HOUR = 3_600_000
BASE = 110_000
SPREAD = 10
S_MED = 7
EUR = f3.make_spec(5, 100_000.0, S_MED)
XAU = f3.make_spec(3, 100.0, 163)
START = date(2016, 6, 1)  # a Wednesday, London summer time


@dataclass
class Scenario:
    name: str
    ts: np.ndarray
    bid: np.ndarray
    ask: np.ndarray
    windows: list[w.Day]
    spec: f3.Spec = EUR
    m: float = 1.0
    in_gap: Callable[[int, int], bool] | None = None
    gap_records: list[dict[str, Any]] = field(default_factory=list)
    blocked: np.ndarray | None = None
    trade_from: int = 0
    expected_days: dict[str, tuple[str, str]] = field(default_factory=dict)
    first_of_day: list[int] = field(default_factory=list)

    def run(self) -> f3.Log:
        return f3.run(self.ts, self.bid, self.ask, self.windows, self.spec, f3.Variant.of(self.m), trade_from=self.trade_from,
                      in_gap=self.in_gap, blocked=self.blocked)


@dataclass
class Day:
    """A warm / quiet day (``quiet`` = range, 360 session ticks) or a trade day (``path`` only)."""

    quiet: int | None = None
    open_age: int | None = MIN
    open_bid: int = BASE
    path: tuple[tuple[int, int], ...] = ()
    exit_tick: bool = True
    spread: int = SPREAD
    expect: tuple[str, str] | None = None
    quiet_ticks: int = 360
    at_t0: tuple[int, ...] = ()  # bids of ticks stamped exactly t0, in arrival order (the last one is O)


def weekdays(start: date, n: int) -> list[w.Day]:
    out: list[w.Day] = []
    d = start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(w.make_day(d))
        d += timedelta(days=1)
    return out


def warm(rng: int = 300, n: int = 20, lo_hi: Sequence[int] | None = None) -> list[Day]:
    """``n`` quiet days. ``lo_hi``: a cycle of ranges (e.g. 300 / 301 for the half-up median)."""
    ranges = list(lo_hi) if lo_hi else [rng]
    return [Day(quiet=ranges[i % len(ranges)]) for i in range(n)]


def build(name: str, days: Sequence[Day], *, m: float = 1.0, start: date = START, **kw: Any) -> Scenario:
    table = weekdays(start, len(days))
    rows: list[tuple[int, int, int]] = []
    first: list[int] = []
    for row, d in zip(table, days, strict=True):
        first.append(len(rows))
        if d.open_age is not None:
            rows.append((row.t0_ms - d.open_age, d.open_bid, d.spread))
        rows += [(row.t0_ms, b, d.spread) for b in d.at_t0]
        if d.quiet is not None:
            rows += [(row.t0_ms + i * MIN, BASE + (d.quiet if i % 2 else 0), d.spread) for i in range(d.quiet_ticks)]
        rows += [(row.t0_ms + off, b, d.spread) for off, b in d.path]
        if d.exit_tick:
            rows.append((row.exit_ms, rows[-1][1], d.spread))
    ts = np.array([r[0] for r in rows], dtype=np.int64)
    bid = np.array([r[1] for r in rows], dtype=np.int64)
    ask = bid + np.array([r[2] for r in rows], dtype=np.int64)
    if (np.diff(ts) < 0).any() or ((np.diff(ts) == 0).any() and not any(d.at_t0 for d in days)):
        raise ValueError(f"{name}: tick times must increase (equal stamps only for at_t0)")
    expected = {row.day_key: d.expect for row, d in zip(table, days, strict=True) if d.expect is not None}
    return Scenario(name, ts, bid, ask, table, m=m, expected_days=expected, first_of_day=first, **kw)


def thr(m: float, m20: int = 300) -> int:
    f = Fraction(m)
    return -(-f.numerator * m20 // f.denominator)


def dist(m: float, m20: int = 300) -> int:
    f = Fraction(m)
    return (f.numerator * m20 + f.denominator) // (2 * f.denominator)


ENTRY = ("ENTRY", "SIGNAL")
NO_TRIGGER = ("NO_SIGNAL", "NO_TRIGGER")


def g01_triggers(m: float = 1.0) -> Scenario:
    """Triggers, boundary, exits. After 20 warm days (WARMUP_M20 each): d0 short exactly at O + thr, then a bid far below: TP
    (target O, filled at O although the tick is better); d1 one point short of the threshold: NO_TRIGGER; d2 long at O - thr,
    then a bid above O: TP; d3 long, then a bid at the stop: SL; d4 short, then an ask beyond the stop: SL; d5 short, no
    target / stop reached: TIME_EXIT; d6 the break comes 6 hours after t0 (outside the session): NO_TRIGGER; d7 the open tick is
    5 min 1 s old: NO_OPEN; d8 long that reaches O exactly with the ask-side rule (bid >= O): TP; d9 the trigger on the
    tick right after t0 (1 ms); d10 short whose target (ask <= O) is reached exactly: TP."""
    t, d = thr(m), dist(m)
    days = [*warm(),
        Day(path=((MIN, BASE + t), (2 * MIN, BASE - 50)), expect=ENTRY),
        Day(path=((MIN, BASE + t - 1),), expect=NO_TRIGGER),
        Day(path=((MIN, BASE - t), (2 * MIN, BASE + 5)), expect=ENTRY),
        Day(path=((MIN, BASE - t), (2 * MIN, BASE - t - d - 10)), expect=ENTRY),
        Day(path=((MIN, BASE + t), (2 * MIN, BASE + t + d + 10)), expect=ENTRY),
        Day(path=((MIN, BASE + t), (2 * MIN, BASE + t - 20)), expect=ENTRY),
        Day(path=((6 * HOUR, BASE + 2 * t),), expect=NO_TRIGGER),
        Day(path=((MIN, BASE + 2 * t),), open_age=301_000, expect=("NO_SIGNAL", "NO_OPEN")),
        Day(path=((MIN, BASE - t), (2 * MIN, BASE)), expect=ENTRY),
        Day(path=((1, BASE + t), (MIN, BASE + t - 5)), expect=ENTRY),
        Day(path=((MIN, BASE + t), (2 * MIN, BASE - 10)), expect=ENTRY),
    ]
    return build(f"G-01-M{int(m * 10)}", days, m=m)


def g02_skips() -> Scenario:
    """20 warm days of range 200 (M20s = 200, m = 1: D = 100 < 15 * 7): d0 SKIPPED_COST; d1 before ``trade_from``:
    WARMUP_DATA (the first trade day is made a warm-up day)."""
    days = [*warm(200), Day(path=((MIN, BASE + 200), (2 * MIN, BASE + 150)), expect=("SKIP", "WARMUP_DATA")),
                        Day(path=((MIN, BASE + 200), (2 * MIN, BASE + 150)), expect=("SKIP", "SKIPPED_COST"))]
    sc = build("G-02", days)
    sc.trade_from = sc.first_of_day[21]
    return sc


def g03_size() -> Scenario:
    """20 warm days of range 22000: M20s = 22000, D = 11000 points: the lot size is below one step: SKIPPED_SIZE."""
    days = [*warm(22_000), Day(path=((MIN, BASE + 22_000), (2 * MIN, BASE + 21_000)), expect=("SKIP", "SKIPPED_SIZE"))]
    return build("G-03", days)


def g04_data_defects(m: float = 1.0) -> Scenario:
    """The exit tick comes at or after the rollover (summer: 21:00 UTC = t0 + 14 h): a late time exit: DATA_DEFECT; the stop
    hit by the late tick: SL_DATA_DEFECT; the target hit by the late tick: TP_DATA_DEFECT; an exit tick one tick before the
    rollover (t0 + 13 h 50): TIME_EXIT."""
    t, d = thr(m), dist(m)
    days = [*warm(),
        Day(path=((MIN, BASE + t), (14 * HOUR, BASE + t - 20)), exit_tick=False, expect=ENTRY),
        Day(path=((MIN, BASE + t), (14 * HOUR, BASE + t + d + 40)), exit_tick=False, expect=ENTRY),
        Day(path=((MIN, BASE + t), (14 * HOUR, BASE - 300)), exit_tick=False, expect=ENTRY),
        Day(path=((MIN, BASE + t), (13 * HOUR + 50 * MIN, BASE + t - 20)), exit_tick=False, expect=ENTRY),
    ]
    return build(f"G-04-M{int(m * 10)}", days, m=m)


def g05_gaps() -> Scenario:
    """Gap span ``[t0 - 5 min, ts(trigger)]``: d0 a SOURCE_GAP across the trigger tick: blocked; d1 an INSTRUMENT_GAP ending 4
    minutes before t0: blocked; d2 one ending 6 minutes before t0: ENTRY; d3 a gap starting after the trigger tick: ENTRY; d4
    DAILY_BREAK / MICRO_GAP across the trigger (not blocking): ENTRY."""
    days = [*warm(), *(Day(path=((MIN, BASE + 300), (3 * MIN, BASE - 50)), expect=ENTRY) for _ in range(5))]
    days[20].expect = ("SKIP", "SKIPPED_BLOCKED:gap")
    days[21].expect = ("SKIP", "SKIPPED_BLOCKED:gap")
    sc = build("G-05", days)
    d0, d1, d2, d3, d4 = sc.windows[20:]
    recs: list[dict[str, Any]] = [
        {"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": d0.t0_ms + 30_000, "end_ms": d0.t0_ms + 90_000},
        {"symbol": "EURUSD", "kind": "INSTRUMENT_GAP", "start_ms": d1.t0_ms - 20 * MIN, "end_ms": d1.t0_ms - 4 * MIN},
        {"symbol": "EURUSD", "kind": "INSTRUMENT_GAP", "start_ms": d2.t0_ms - 20 * MIN, "end_ms": d2.t0_ms - 6 * MIN},
        {"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": d3.t0_ms + 90_000, "end_ms": d3.t0_ms + 120_000},
        {"symbol": "EURUSD", "kind": "DAILY_BREAK", "start_ms": d4.t0_ms + 30_000, "end_ms": d4.t0_ms + 90_000},
        {"symbol": "EURUSD", "kind": "MICRO_GAP", "start_ms": d4.t0_ms + 20_000, "end_ms": d4.t0_ms + 100_000},
    ]
    sc.gap_records = recs
    sc.in_gap = GapIndex(recs, "EURUSD").in_gap
    return sc


def g06_last_tick() -> Scenario:
    """The trigger tick is the last tick: SKIP / LAST_TICK."""
    days = [*warm(), Day(path=((MIN, BASE + 300),), exit_tick=False, expect=("SKIP", "LAST_TICK"))]
    return build("G-06", days)


def g07_end_of_test() -> Scenario:
    """The position is open on the last tick: END_OF_TEST."""
    days = [*warm(), Day(path=((MIN, BASE + 300), (2 * MIN, BASE + 310)), exit_tick=False, expect=ENTRY)]
    return build("G-07", days)


def g08_policy() -> Scenario:
    """Data policy codes on the trigger tick: P1 refuses d0, P3 d2; d1 and d3 carry no code and enter."""
    days = [*warm(), *(Day(path=((MIN, BASE + 300), (3 * MIN, BASE - 50)), expect=ENTRY) for _ in range(4))]
    days[20].expect = ("SKIP", "SKIPPED_BLOCKED:P1")
    days[22].expect = ("SKIP", "SKIPPED_BLOCKED:P3")
    sc = build("G-08", days)
    blocked = np.zeros(len(sc.ts), dtype=np.uint8)
    for row, code in ((sc.windows[20], 1), (sc.windows[22], 3)):
        blocked[int(np.flatnonzero(sc.ts == row.t0_ms + MIN)[0])] = code
    sc.blocked = blocked
    return sc


def g09_median_and_thin() -> Scenario:
    """Ranges alternate 300 / 301: an even count, the median is ``(300 + 301 + 1) // 2 = 301`` (half up). m = 3/2: threshold
    ``ceil(451.5) = 452`` (O + 451 does not trigger on d0, O + 452 does on d1), ``D = (903 + 2) // 4 = 226``. Then 10 THIN
    sessions (299 distinct minutes, range 500) stay out of the history: M20s stays 301; d3 repeats the trigger."""
    thin = [Day(quiet=500, quiet_ticks=299) for _ in range(10)]
    days = [*warm(lo_hi=(300, 301)),
        Day(path=((MIN, BASE + 451),), expect=NO_TRIGGER),
        Day(path=((MIN, BASE + 452), (2 * MIN, BASE + 440)), expect=ENTRY),
        *thin,
        Day(path=((MIN, BASE + 452), (2 * MIN, BASE + 440)), expect=ENTRY),
    ]
    return build("G-09", days, m=1.5)


def g10_ticks_at_t0() -> Scenario:
    """D-109 (audit L-6): ticks stamped exactly t0 never trigger. d0 two ticks at t0 (bid O + 900 then O): O is the LAST tick, the
    first one far from it triggers nothing: NO_TRIGGER; d1 the same but a later tick (t0 + 1 min) at O + 300 triggers: ENTRY; d2 a
    single tick at t0 and the break right after it: ENTRY."""
    days = [*warm(),
            Day(open_age=None, at_t0=(BASE + 900, BASE), path=((MIN, BASE + 10),), expect=NO_TRIGGER),
            Day(open_age=None, at_t0=(BASE - 900, BASE), path=((MIN, BASE + 300), (2 * MIN, BASE - 50)), expect=ENTRY),
            Day(open_age=None, at_t0=(BASE,), path=((MIN, BASE + 300), (2 * MIN, BASE - 50)), expect=ENTRY)]
    return build("G-10", days)


def random_walk(seed: int, days: int = 100, m: float = 1.0, spec: f3.Spec = EUR, base: int = BASE, step: int = 20,
                spread: int = SPREAD, start: date = START) -> Scenario:
    """A tick every 20 s from one minute before t0 to the exit on every weekday, a random walk: no hand-made expectations."""
    rng = np.random.default_rng(seed)
    table = weekdays(start, days)
    ts = np.concatenate([np.arange(d.t0_ms - MIN, d.exit_ms + 1, 20_000, dtype=np.int64) for d in table])
    bid = base + np.cumsum(rng.integers(-step, step + 1, len(ts))).astype(np.int64)
    return Scenario(f"G-RW-{seed}", ts, bid, bid + spread, table, spec=spec, m=m)


ALL: dict[str, Callable[[], Scenario]] = {
    "G-01": g01_triggers, "G-01-M15": lambda: g01_triggers(1.5), "G-01-M20": lambda: g01_triggers(2.0),
    "G-02": g02_skips, "G-03": g03_size, "G-04": g04_data_defects, "G-04-M20": lambda: g04_data_defects(2.0),
    "G-05": g05_gaps, "G-06": g06_last_tick, "G-07": g07_end_of_test, "G-08": g08_policy, "G-09": g09_median_and_thin, "G-10": g10_ticks_at_t0,
}
