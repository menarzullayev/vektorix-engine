"""F3 reference (session overreaction reversal): hand-checked synthetic scenarios, positive and negative."""

from datetime import date, timedelta

import numpy as np
import pytest

from vektorix.backtest import f2_windows as w
from vektorix.backtest import f3_reference as f3

SPREAD = 10
BASE = 110_000
SPEC = f3.make_spec(5, 100_000.0, 7)
MIN = 60_000


def weekdays(start: date, n: int) -> list[w.Day]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(w.make_day(d))
        d += timedelta(days=1)
    return out


def history_day(day: w.Day, rng_pts: int) -> list[tuple[int, int]]:
    """A quiet day: one tick a minute in the session, bid alternating BASE / BASE + rng_pts, then the exit tick."""
    out = [(day.t0_ms - MIN, BASE)]
    out += [(day.t0_ms + i * MIN, BASE + (rng_pts if i % 2 else 0)) for i in range(360)]
    out.append((day.exit_ms, BASE))
    return out


def case(path: list[tuple[int, int]], m: float = 1.0, rng_pts: int = 200, exit_tick: bool = True, open_age_ms: int = MIN):
    days = weekdays(date(2016, 6, 1), 21)
    ticks: list[tuple[int, int]] = []
    for d in days[:20]:
        ticks += history_day(d, rng_pts)
    d = days[20]
    ticks.append((d.t0_ms - open_age_ms, BASE))
    ticks += [(d.t0_ms + off, b) for off, b in path]
    if exit_tick:
        ticks.append((d.exit_ms, ticks[-1][1]))
    ts = np.array([t for t, _ in ticks], dtype=np.int64)
    bid = np.array([b for _, b in ticks], dtype=np.int64)
    return f3.run(ts, bid, bid + SPREAD, days, SPEC, f3.Variant.of(m)), d


def last_day(log):
    return log.days[-1]


def exits(log):
    return [(e[4], e[7]) for e in log.events if e[2] == "EXIT"]


def test_warmup_then_m20_is_the_median_of_previous_sessions() -> None:
    log, _ = case([(MIN, BASE + 50)])
    assert all(r[10] == "WARMUP_M20" for r in log.days[:20])
    assert last_day(log)[7] == 200.0 and last_day(log)[9:] == ("NO_SIGNAL", "NO_TRIGGER")


def test_short_trigger_target_open_filled_at_open() -> None:
    # m = 1, M20 = 200: short when bid >= O + 200; D = (200 + 1) // 2 = 100 -> below L3 (105): use a larger range
    log, d = case([(MIN, BASE + 300), (2 * MIN, BASE - 50)], rng_pts=300)
    entry = next(e for e in log.events if e[2] == "ENTRY")
    assert entry[3] == "S" and entry[4] == BASE + 300 and entry[5] == BASE + 300 + 150
    assert exits(log) == [(BASE, "TP")]
    assert last_day(log)[8] == d.t0_ms + MIN


def test_boundary_one_point_short_of_the_threshold_does_not_trigger() -> None:
    log, _ = case([(MIN, BASE + 299)], rng_pts=300)
    assert last_day(log)[9:] == ("NO_SIGNAL", "NO_TRIGGER")


def test_long_trigger_and_stop() -> None:
    log, _ = case([(MIN, BASE - 300), (2 * MIN, BASE - 460)], rng_pts=300)
    entry = next(e for e in log.events if e[2] == "ENTRY")
    assert entry[3] == "L" and entry[4] == BASE - 300 + SPREAD and entry[5] == BASE - 300 + SPREAD - 150
    assert exits(log) == [(BASE - 460, "SL")]


def test_m_three_halves_distance_rounds_half_up() -> None:
    # M20 = 300, m = 3/2: threshold 450, D = (3 * 300 + 2) // 4 = 225 (exact 225)
    log, _ = case([(MIN, BASE + 450), (2 * MIN, BASE + 460)], m=1.5, rng_pts=300)
    entry = next(e for e in log.events if e[2] == "ENTRY")
    assert entry[5] - entry[4] == 225
    log, _ = case([(MIN, BASE + 449)], m=1.5, rng_pts=300)
    assert last_day(log)[9:] == ("NO_SIGNAL", "NO_TRIGGER")


def test_trigger_after_six_hours_is_ignored_and_stale_open_blocks() -> None:
    log, _ = case([(6 * 3_600_000, BASE + 900)], rng_pts=300)
    assert last_day(log)[9:] == ("NO_SIGNAL", "NO_TRIGGER")
    log, _ = case([(MIN, BASE + 900)], rng_pts=300, open_age_ms=301_000)
    assert last_day(log)[9:] == ("NO_SIGNAL", "NO_OPEN")


def test_small_range_is_skipped_by_l3() -> None:
    log, _ = case([(MIN, BASE + 200)], rng_pts=200)  # D = 100 < 105
    assert last_day(log)[9:] == ("SKIP", "SKIPPED_COST")


def test_time_exit_and_variant_guard() -> None:
    log, _ = case([(MIN, BASE + 300), (2 * MIN, BASE + 280)], rng_pts=300)
    assert exits(log) == [(BASE + 280 + SPREAD, "TIME_EXIT")]
    with pytest.raises(ValueError):
        f3.Variant.of(0.5)


def test_thin_session_stays_out_of_history() -> None:
    days = weekdays(date(2016, 6, 1), 2)
    ticks = [(days[0].t0_ms + i * MIN, BASE + i) for i in range(299)] + [(days[1].t0_ms + i * MIN, BASE) for i in range(360)]
    ts = np.array([t for t, _ in ticks], dtype=np.int64)
    bid = np.array([b for _, b in ticks], dtype=np.int64)
    log = f3.run(ts, bid, bid + SPREAD, days, SPEC, f3.Variant.of(1))
    assert [r[4] for r in log.days] == [299, 360]
