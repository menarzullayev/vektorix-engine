"""Synthetic F1 scenarios (Asian-range breakout, D-106) for the three-engine parity harness.

Every builder returns a ``Scenario``: RAW ticks (``ts`` / ``bid`` / ``ask`` int64; the harness stresses them for a V2 cost
view), the day table (``windows``, ``f1_windows.F1Day`` rows), the engine inputs that are not ticks (``spec``, ``tp``,
``in_gap`` + ``gap_records``, ``blocked``, ``trade_from``) and the EXPECTED ``days`` decisions worked out by hand
(``expected_days``: day_key -> (decision, reason)). The EA, the reference and Nautilus must all reproduce the log.

Geometry used throughout (EURUSD scale, points): range ticks once a minute for 420 minutes alternating ``lo`` / ``hi``
(``H = BASE + 300``, ``L = BASE``, ``R = 300``), buffer ``b = s_med = 7``, spread 10. A path tick is ``(ms after a1, bid)``.
Long trigger (D-109): raw ASK ``>= H + 7 = BASE + 307``, i.e. a bid of ``H - 3`` already triggers; a bid of ``BASE + 307`` or more
does too and fills at ``bid + 10``. Short trigger: raw bid ``<= BASE - 7``, fill = bid.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import numpy as np

from vektorix.backtest import f1_reference as f1
from vektorix.backtest import f1_windows as fw
from vektorix.backtest.data_policy import GapIndex

MIN = 60_000
HOUR = 3_600_000
BASE = 110_000
SPREAD = 10
S_MED = 7
RANGE = 300
EUR = f1.Spec(digits=5, contract_size=100_000.0, s_med=S_MED)
XAU = f1.Spec(digits=3, contract_size=100.0, s_med=163)
START = date(2016, 7, 4)  # a Monday, London summer time


@dataclass
class Scenario:
    name: str
    ts: np.ndarray
    bid: np.ndarray
    ask: np.ndarray
    windows: list[fw.F1Day]
    spec: f1.Spec = EUR
    tp: float | None = None
    in_gap: Callable[[int, int], bool] | None = None
    gap_records: list[dict[str, Any]] = field(default_factory=list)
    blocked: np.ndarray | None = None
    trade_from: int = 0
    expected_days: dict[str, tuple[str, str]] = field(default_factory=dict)
    first_of_day: list[int] = field(default_factory=list)  # index of the first tick of every day

    def run(self) -> f1.Log:
        return f1.run(self.ts, self.bid, self.ask, self.windows, self.spec, f1.Variant.of(self.tp), trade_from=self.trade_from,
                      in_gap=self.in_gap, blocked=self.blocked)


@dataclass
class Day:
    """One London day as ticks: ``range_minutes`` range ticks, ``path`` ticks after a1, optionally the exit tick."""

    low: int = BASE
    high: int = BASE + RANGE
    path: tuple[tuple[int, int], ...] = ()
    range_minutes: int = 420
    exit_tick: bool = True
    spread: int = SPREAD
    expect: tuple[str, str] | None = None


def weekdays(start: date, n: int) -> list[fw.F1Day]:
    out: list[fw.F1Day] = []
    d = start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(fw.make_day(d))
        d += timedelta(days=1)
    return out


def build(name: str, days: Sequence[Day], *, tp: float | None = None, start: date = START, **kw: Any) -> Scenario:
    table = weekdays(start, len(days))
    rows: list[tuple[int, int, int]] = []
    first_of_day: list[int] = []
    for row, d in zip(table, days, strict=True):
        first_of_day.append(len(rows))
        rows += [(row.a0_ms + i * MIN, d.low if i % 2 else d.high, d.spread) for i in range(d.range_minutes)]
        rows += [(row.a1_ms + off, b, d.spread) for off, b in d.path]
        if d.exit_tick:
            last = rows[-1][1]
            rows.append((row.exit_ms, last, d.spread))
    ts = np.array([r[0] for r in rows], dtype=np.int64)
    bid = np.array([r[1] for r in rows], dtype=np.int64)
    ask = bid + np.array([r[2] for r in rows], dtype=np.int64)
    if (np.diff(ts) <= 0).any():
        raise ValueError(f"{name}: tick times must be strictly increasing")
    expected = {row.day_key: d.expect for row, d in zip(table, days, strict=True) if d.expect is not None}
    return Scenario(name, ts, bid, ask, table, tp=tp, expected_days=expected, first_of_day=first_of_day, **kw)


H = BASE + RANGE
L = BASE
NO_BREAK = ("NO_SIGNAL", "NO_BREAK")
ENTRY = ("ENTRY", "SIGNAL")


def f01_breakouts(tp: float | None = None) -> Scenario:
    """Long / short breakouts, the buffer boundary, stops, empty days and the L3 / size skips.

    d0 long, but before ``trade_from`` (WARMUP_DATA); d1 long: the ask H+6 (bid H-4) does NOT trigger, the ask H+7 (bid H-3)
    does, fill H+7 (time exit); d2 short: L-6 no,
    L-7 yes; d3 short stopped (ask >= H+7); d4 long stopped (bid <= L-7); d5 inside the buffer both ways: NO_BREAK; d6 the
    break comes at e1 exactly (outside ``[a1, e1)``): NO_BREAK; d7 299 minutes: THIN_WINDOW; d8 H == L: FLAT_RANGE; d9 range
    50: D < 15 * s_med: SKIPPED_COST; d10 range 12000: SKIPPED_SIZE; d11 a trigger tick shared by one more tick.
    """
    days = [
        Day(path=((60_000, H + 7),), expect=("SKIP", "WARMUP_DATA")),
        Day(path=((60_000, H - 4), (120_000, H - 3), (180_000, H + 20)), expect=ENTRY),
        Day(path=((60_000, L - 6), (120_000, L - 7), (180_000, L - 30)), expect=ENTRY),
        Day(path=((60_000, L - 7), (120_000, H + 10), (180_000, H + 50)), expect=ENTRY),
        Day(path=((60_000, H + 7), (120_000, L - 7), (180_000, L - 90)), expect=ENTRY),
        Day(path=((60_000, H - 4), (120_000, L - 6)), expect=NO_BREAK),
        Day(path=((5 * HOUR, H + 400),), expect=NO_BREAK),
        Day(path=((60_000, H + 400),), range_minutes=299, expect=("NO_SIGNAL", "THIN_WINDOW")),
        Day(path=((60_000, BASE + 400),), low=BASE, high=BASE, expect=("NO_SIGNAL", "FLAT_RANGE")),
        Day(path=((60_000, BASE + 57),), high=BASE + 50, expect=("SKIP", "SKIPPED_COST")),
        Day(path=((60_000, BASE + 12_007),), high=BASE + 12_000, expect=("SKIP", "SKIPPED_SIZE")),
        Day(path=((60_000, H + 7), (60_000 + 1, H + 9), (180_000, H + 12)), expect=ENTRY),
    ]
    sc = build("F-01" if tp is None else f"F-01-T{int(tp)}", days, tp=tp)
    sc.trade_from = sc.first_of_day[1]
    return sc


def f08_ask_trigger_and_raw_l3() -> Scenario:
    """D-109: the long trigger reads the RAW ASK, the L3 test the RAW fill, in every cost view.

    d0 range 300: the ask H+6 (bid H-4) and a bid L-6 trigger nothing: NO_BREAK; d1 the bid is still below H+7 (H-3) but the
    ask is at H+7: long ENTRY at the ask; the next days have a range of 88 (``H = BASE + 88``, ``L = BASE``): d2 long, ask
    H+7, raw ``D = ask - (L - 7)`` = 102: SKIPPED_COST; d3 ``D`` 104: SKIPPED_COST; d4 ``D`` 105: ENTRY (the boundary passes); d5 short
    bid L-7, raw ``D = (H + 7) - bid`` = 102: SKIPPED_COST; d6 104: SKIPPED_COST; d7 105: ENTRY; d8 a raw spread of 110 makes
    one tick satisfy both sides (ask >= H+7 and bid <= L-7): the long side wins, and its stop (L-7) is already reached by that
    very bid: SKIPPED_BEYOND_LEVEL (the only way to reach that skip)."""
    r = 88
    hi = BASE + r
    days = [
        Day(path=((60_000, H - 4), (120_000, L - 6)), expect=NO_BREAK),
        Day(path=((60_000, H - 4), (120_000, H - 3), (180_000, H + 20)), expect=ENTRY),
        Day(high=hi, path=((60_000, hi - 3), (180_000, hi - 5)), expect=("SKIP", "SKIPPED_COST")),  # ask hi + 7: D = 102
        Day(high=hi, path=((60_000, hi - 1), (180_000, hi - 5)), expect=("SKIP", "SKIPPED_COST")),  # ask hi + 9: D = 104
        Day(high=hi, path=((60_000, hi), (180_000, hi - 5)), expect=ENTRY),  # ask hi + 10: D = 105
        Day(high=hi, path=((60_000, L - 7), (180_000, L - 5)), expect=("SKIP", "SKIPPED_COST")),  # D = 102
        Day(high=hi, path=((60_000, L - 9), (180_000, L - 5)), expect=("SKIP", "SKIPPED_COST")),  # D = 104
        Day(high=hi, path=((60_000, L - 10), (180_000, L - 5)), expect=ENTRY),  # D = 105
        Day(high=hi, spread=110, path=((60_000, L - 7), (180_000, L - 5)), expect=("SKIP", "SKIPPED_BEYOND_LEVEL")),
    ]
    return build("F-08", days)


def f02_targets(tp: float | None = 1) -> Scenario:
    """Target semantics (tp = 1 by default; fill = ask = BASE + 317 long / bid = BASE - 7 short, R = 300).

    d0 long, ask-side target BASE + 617 reached exactly by a bid of BASE + 617: TP at the target; d1 one point short (bid
    BASE + 616): not reached, TIME_EXIT; d2 short, target BASE - 307 reached by ask = bid + 10 = BASE - 307: TP; d3 short, one
    point short: TIME_EXIT; d4 long, a bid far beyond the target: the limit still fills AT the target; d5 long, the stop
    (bid <= L - 7) comes before the target: SL; d6 short, bid far below: TP at the target; d7 long reaching the target on the
    very tick the position was opened plus one: still TP.
    """
    days = [
        Day(path=((60_000, H + 7), (120_000, BASE + 617)), expect=ENTRY),
        Day(path=((60_000, H + 7), (120_000, BASE + 616)), expect=ENTRY),
        Day(path=((60_000, L - 7), (120_000, BASE - 317)), expect=ENTRY),
        Day(path=((60_000, L - 7), (120_000, BASE - 316)), expect=ENTRY),
        Day(path=((60_000, H + 7), (120_000, BASE + 2_000)), expect=ENTRY),
        Day(path=((60_000, H + 7), (120_000, L - 7), (180_000, BASE + 2_000)), expect=ENTRY),
        Day(path=((60_000, L - 7), (120_000, BASE - 2_000)), expect=ENTRY),
        Day(path=((60_000, H + 7), (61_000, BASE + 617)), expect=ENTRY),
    ]
    return build(f"F-02-T{'N' if tp is None else int(tp)}", days, tp=tp)


def f03_data_defects(tp: float | None = 1) -> Scenario:
    """Exit tick at or after the rollover (summer: 21:00 UTC = a1 + 15 h; exit_ms is 20:45): the labels are only labels.

    d0 time exit on the first tick after a 15 hour hole: DATA_DEFECT; d1 the stop is hit by that late tick: SL_DATA_DEFECT; d2
    the target is hit by that late tick: TP_DATA_DEFECT (tp = 1 or 2; with no target the same tick is a DATA_DEFECT time
    exit); d3 an exit one tick BEFORE the rollover (20:50): plain TIME_EXIT.
    """
    days = [
        Day(path=((60_000, H + 7), (15 * HOUR, BASE + 320)), exit_tick=False, expect=ENTRY),
        Day(path=((60_000, H + 7), (15 * HOUR, L - 100)), exit_tick=False, expect=ENTRY),
        Day(path=((60_000, H + 7), (15 * HOUR, BASE + 1_400)), exit_tick=False, expect=ENTRY),
        Day(path=((60_000, H + 7), (14 * HOUR + 50 * MIN, BASE + 330)), exit_tick=False, expect=ENTRY),
    ]
    return build(f"F-03-T{'N' if tp is None else int(tp)}", days, tp=tp)


def f04_gaps() -> Scenario:
    """Gap span ``[a0 - 5 min, ts(trigger)]``. d0 a SOURCE_GAP across the trigger tick: SKIPPED_BLOCKED:gap; d1 an
    INSTRUMENT_GAP ending 4 minutes before a0 (inside the look-around): blocked; d2 one ending 6 minutes before a0: ENTRY; d3 a
    gap that starts after the trigger tick: ENTRY; d4 a DAILY_BREAK / MICRO_GAP across the trigger (not blocking): ENTRY."""
    days = [Day(path=((60_000, H + 7), (180_000, H + 20)), expect=ENTRY) for _ in range(5)]
    days[0].expect = ("SKIP", "SKIPPED_BLOCKED:gap")
    days[1].expect = ("SKIP", "SKIPPED_BLOCKED:gap")
    sc = build("F-04", days)
    d0, d1, d2, d3, d4 = sc.windows
    recs: list[dict[str, Any]] = [
        {"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": d0.a1_ms + 30_000, "end_ms": d0.a1_ms + 90_000},
        {"symbol": "EURUSD", "kind": "INSTRUMENT_GAP", "start_ms": d1.a0_ms - 20 * MIN, "end_ms": d1.a0_ms - 4 * MIN},
        {"symbol": "EURUSD", "kind": "INSTRUMENT_GAP", "start_ms": d2.a0_ms - 20 * MIN, "end_ms": d2.a0_ms - 6 * MIN},
        {"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": d3.a1_ms + 90_000, "end_ms": d3.a1_ms + 120_000},
        {"symbol": "EURUSD", "kind": "DAILY_BREAK", "start_ms": d4.a1_ms + 30_000, "end_ms": d4.a1_ms + 90_000},
        {"symbol": "EURUSD", "kind": "MICRO_GAP", "start_ms": d4.a1_ms + 20_000, "end_ms": d4.a1_ms + 100_000},
    ]
    sc.gap_records = recs
    sc.in_gap = GapIndex(recs, "EURUSD").in_gap
    return sc


def f05_last_tick() -> Scenario:
    """The trigger tick is the last tick of the test: SKIP / LAST_TICK (a day before it enters normally)."""
    days = [Day(path=((60_000, H + 7), (180_000, H + 20)), expect=ENTRY),
            Day(path=((60_000, L - 7),), exit_tick=False, expect=("SKIP", "LAST_TICK"))]
    return build("F-05", days)


def f06_end_of_test() -> Scenario:
    """The position is still open on the last tick: END_OF_TEST at that tick (long without, short with a target on the way)."""
    days = [Day(path=((60_000, H + 7), (120_000, H + 25)), exit_tick=False, expect=ENTRY)]
    return build("F-06", days)


def f07_policy() -> Scenario:
    """Data policy codes on the trigger tick: P2 refuses day 0, P3 day 2; days 1 and 3 carry no code and enter."""
    days = [Day(path=((60_000, H + 7), (180_000, H + 20)), expect=ENTRY) for _ in range(4)]
    days[0].expect = ("SKIP", "SKIPPED_BLOCKED:P2")
    days[2].expect = ("SKIP", "SKIPPED_BLOCKED:P3")
    sc = build("F-07", days)
    blocked = np.zeros(len(sc.ts), dtype=np.uint8)
    for row, code in ((sc.windows[0], 2), (sc.windows[2], 3)):
        blocked[int(np.flatnonzero(sc.ts == row.a1_ms + 60_000)[0])] = code
    sc.blocked = blocked
    return sc


def random_walk(seed: int, days: int = 40, tp: float | None = None, spec: f1.Spec = EUR, base: int = BASE, step: int = 20,
                spread: int = SPREAD, start: date = START) -> Scenario:
    """A tick every 20 s from a0 to the exit on every weekday, bid a random walk of integer steps in ``[-step, step]``. No
    hand-made expectations: the engines are compared with each other."""
    rng = np.random.default_rng(seed)
    table = weekdays(start, days)
    parts = [np.arange(d.a0_ms, d.exit_ms + 1, 20_000, dtype=np.int64) for d in table]
    ts = np.concatenate(parts)
    bid = base + np.cumsum(rng.integers(-step, step + 1, len(ts))).astype(np.int64)
    return Scenario(f"F-RW-{seed}", ts, bid, bid + spread, table, spec=spec, tp=tp)


ALL: dict[str, Callable[[], Scenario]] = {
    "F-01": f01_breakouts, "F-01-T1": lambda: f01_breakouts(1), "F-01-T2": lambda: f01_breakouts(2),
    "F-08": f08_ask_trigger_and_raw_l3, "F-02": f02_targets, "F-02-T2": lambda: f02_targets(2), "F-02-TN": lambda: f02_targets(None),
    "F-03": f03_data_defects, "F-03-T2": lambda: f03_data_defects(2), "F-03-TN": lambda: f03_data_defects(None),
    "F-04": f04_gaps, "F-05": f05_last_tick, "F-06": f06_end_of_test, "F-07": f07_policy,
}
