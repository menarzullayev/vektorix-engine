# mypy: disable-error-code="no-untyped-call, attr-defined, arg-type"
"""D-109 (F1_F3_F4_CODE_AUDIT): positive and negative tests for the audit's survived mutations and for the decided changes.

F1: the long trigger reads the RAW ASK, L3 the RAW fill, exact 300 minutes; F3: ``late`` to the millisecond, ``ceil`` on the long
side, half-up ``D``, the 300 minute history rule, the current day never in its own median, ticks at ``t0``; F4: the calendar
weekly exit, ``DATA_DEFECT`` by lateness alone, ``holiday_week`` (every closure kind), ``_observed``; G9 at exactly 2 %.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from tests.unit import test_f1_reference as t1
from tests.unit import test_f3_reference as t3
from tests.unit import test_f4_reference as t4
from vektorix.backtest import costs as cs
from vektorix.backtest import f1_reference as f1
from vektorix.backtest import f2_reference as f2
from vektorix.backtest import f2_windows as w
from vektorix.backtest import f3_reference as f3
from vektorix.backtest import f4_reference as f4

MIN = 60_000

# ------------------------------------------------------------------------------------------------------ F1: trigger on the raw ask


def _ask_case(path: list[tuple[int, int]], **kw):  # type: ignore[no-untyped-def]
    return t1.one_day(path, **kw)


def test_f1_long_trigger_needs_the_ask_not_the_bid() -> None:
    # H = BASE + 300, b = 7, spread 10: ask H + 6 (bid H - 4) does not trigger, ask H + 7 (bid H - 3) does; the bid is below H + 7
    log, _ = _ask_case([(MIN, t1.BASE + 296)])
    assert log.days[0][6:] == ("NO_SIGNAL", "NO_BREAK")
    log, day = _ask_case([(MIN, t1.BASE + 297), (2 * MIN, t1.BASE + 330)])
    entry = next(e for e in log.events if e[2] == "ENTRY")
    assert entry[1] == day.a1_ms + MIN and entry[3] == "L" and entry[4] == t1.BASE + 307 and log.days[0][5] == entry[1]


def test_f1_short_trigger_is_still_the_bid() -> None:
    log, _ = _ask_case([(MIN, t1.BASE - 6)])
    assert log.days[0][6:] == ("NO_SIGNAL", "NO_BREAK")
    log, _ = _ask_case([(MIN, t1.BASE - 7), (2 * MIN, t1.BASE - 20)])
    assert next(e for e in log.events if e[2] == "ENTRY")[3:5] == ("S", t1.BASE - 7)


def test_f1_trigger_uses_the_raw_ask_in_a_stressed_view() -> None:
    """The stressed ask is wider (a stressed ask H + 6 + 5 would trigger); the signal must keep reading the raw ask."""
    day = t1.fw.make_day(date(2016, 7, 5))
    ts, bid, ask = t1.arrays(t1.day_ticks(day, t1.BASE, t1.BASE + 300, [(MIN, t1.BASE + 296), (2 * MIN, t1.BASE + 297)]))
    sc = cs.scenario("V2S1", "SWAP0", "EURUSD")
    sbid, sask = cs.stress_ticks(bid.copy(), ask.copy(), sc.spread_mult)
    assert int(sask[420]) >= t1.BASE + 307 > int(ask[420]), "the stressed ask of the first path tick would trigger, the raw one does not"
    log = f1.run(ts, sbid, sask, [day], t1.SPEC, f1.Variant.of(None), signal_bid=bid, signal_ask=ask)
    assert log.days[0][5] == day.a1_ms + 2 * MIN
    wrong = f1.run(ts, sbid, sask, [day], t1.SPEC, f1.Variant.of(None), signal_bid=bid)  # raw ask forgotten: the stressed one triggers
    assert wrong.days[0][5] == day.a1_ms + MIN


def test_f1_one_tick_on_both_sides_the_long_side_wins() -> None:
    # a raw spread >= R + 2 b: R = 88, spread 110: bid L - 7 and ask L + 103 >= H + 7 on the same tick; the long stop L - 7 is reached
    log, _ = _both_sides()
    skip = next(e for e in log.events if e[2] == "SKIP")
    assert skip[3] == "L" and skip[7] == "SKIPPED_BEYOND_LEVEL"


def _both_sides():  # type: ignore[no-untyped-def]
    day = t1.fw.make_day(date(2016, 7, 5))
    rows = [(day.a0_ms + i * MIN, t1.BASE + 88 if i % 2 == 0 else t1.BASE) for i in range(420)] + [(day.a1_ms + MIN, t1.BASE - 7),
                                                                                                     (day.exit_ms, t1.BASE - 7)]
    ts = np.array([r[0] for r in rows], dtype=np.int64)
    bid = np.array([r[1] for r in rows], dtype=np.int64)
    return f1.run(ts, bid, bid + 110, [day], t1.SPEC, f1.Variant.of(None)), day


# ------------------------------------------------------------------------------------------------------ F1: L3 on the raw fill


@pytest.mark.parametrize(("bid_at", "skipped"), [(t1.BASE + 85, True), (t1.BASE + 87, True), (t1.BASE + 88, False)])
@pytest.mark.parametrize("cost", ["BASE", "V2S1", "SS06A"])
def test_f1_l3_boundary_on_the_raw_fill_is_the_same_in_every_cost_view(bid_at: int, skipped: bool, cost: str) -> None:
    """Range 88 (``H = BASE + 88``): the raw long fill is the ask bid + 10, ``D_raw = ask - (L - 7)`` = 102 / 104 / 105."""
    day = t1.fw.make_day(date(2016, 7, 5))
    ticks = t1.day_ticks(day, t1.BASE, t1.BASE + 88, [(MIN, bid_at), (3 * MIN, bid_at - 5)])
    ts, bid, ask = t1.arrays(ticks)
    sc = cs.scenario(cost, "SWAP0", "EURUSD")
    sbid, sask = cs.stress_ticks(bid.copy(), ask.copy(), sc.spread_mult)
    times, weights = cs.rollovers(int(ts[0]), int(ts[-1]))
    log = f1.run(ts, sbid, sask, [day], t1.SPEC, f1.Variant.of(None), costs=cs.Costs(sc, times, weights), signal_bid=bid, signal_ask=ask)
    assert log.days[0][6:] == (("SKIP", "SKIPPED_COST") if skipped else ("ENTRY", "SIGNAL"))


@pytest.mark.parametrize(("bid_at", "skipped"), [(t1.BASE - 7, True), (t1.BASE - 9, True), (t1.BASE - 10, False)])
def test_f1_l3_short_side_boundary(bid_at: int, skipped: bool) -> None:
    """Short: ``D_raw = (H + 7) - bid`` = 102 / 104 / 105."""
    day = t1.fw.make_day(date(2016, 7, 5))
    ts, bid, ask = t1.arrays(t1.day_ticks(day, t1.BASE, t1.BASE + 88, [(MIN, bid_at), (3 * MIN, bid_at + 5)]))
    log = f1.run(ts, bid, ask, [day], t1.SPEC, f1.Variant.of(None))
    assert log.days[0][6:] == (("SKIP", "SKIPPED_COST") if skipped else ("ENTRY", "SIGNAL"))


def test_f1_size_and_stop_still_follow_the_execution_fill() -> None:
    day = t1.fw.make_day(date(2016, 7, 5))
    ts, bid, ask = t1.arrays(t1.day_ticks(day, t1.BASE, t1.BASE + 300, [(MIN, t1.BASE + 307), (3 * MIN, t1.BASE + 310)]))
    sc = cs.scenario("V2S1", "SWAP0", "EURUSD")
    sbid, sask = cs.stress_ticks(bid.copy(), ask.copy(), sc.spread_mult)
    base = f1.run(ts, bid, ask, [day], t1.SPEC, f1.Variant.of(None))
    stressed = f1.run(ts, sbid, sask, [day], t1.SPEC, f1.Variant.of(None), signal_bid=bid, signal_ask=ask)
    e0 = next(e for e in base.events if e[2] == "ENTRY")
    e1 = next(e for e in stressed.events if e[2] == "ENTRY")
    assert e1[4] > e0[4] and e1[5] == e0[5], "a wider execution fill, the same stop level (L - b)"


# ------------------------------------------------------------------------------------------------------ F1: exact 300 minutes, G9


def test_f1_range_with_exactly_300_distinct_minutes_counts_299_does_not() -> None:
    log, _ = t1.one_day([(MIN, t1.BASE + 400)], range_minutes=300)
    assert log.days[0][2] == 300 and log.days[0][6] == "ENTRY"
    log, _ = t1.one_day([(MIN, t1.BASE + 400)], range_minutes=299)
    assert log.days[0][2] == 299 and log.days[0][6:] == ("NO_SIGNAL", "THIN_WINDOW")


def _g9_log(entries: int, defects: int, reason: str = "DATA_DEFECT") -> f1.Log:
    log = f1.Log()
    for i in range(entries):
        log.events.append((i, i, "ENTRY", "L", 1, 1, 1, "SIGNAL"))
    for i in range(defects):
        log.events.append((i, i, "EXIT", "L", 1, 1, 1, reason))
    return log


@pytest.mark.parametrize(("entries", "defects", "unexplained"), [(50, 1, False), (100, 2, False), (100, 3, True), (51, 2, True), (0, 0, False),
                                                                  (1, 0, False)])
def test_g9_two_percent_boundary_in_the_family_function(entries: int, defects: int, unexplained: bool) -> None:
    assert f1.g9_data_defects(_g9_log(entries, defects))["unexplained"] is unexplained
    assert f4.g9_data_defects(_g9_log(entries, defects))["unexplained"] is unexplained


@pytest.mark.parametrize("reason", ["DATA_DEFECT", "SL_DATA_DEFECT", "TP_DATA_DEFECT"])
def test_g9_counts_the_family_labels_and_f2_one_implementation_is_shared(reason: str) -> None:
    log = _g9_log(10, 1, reason)
    assert f1.g9_data_defects(log)["data_defect_exits"] == 1
    assert f1.g9_data_defects(log)["share"] == "1/10"
    # the F2 gate is the same function with its own label set: TP_DATA_DEFECT is not an F2 label, results unchanged
    assert f2.g9_data_defects(log)["data_defect_exits"] == (0 if reason == "TP_DATA_DEFECT" else 1)
    assert f2.g9_data_defects(_g9_log(100, 3))["unexplained"] is True and f2.g9_data_defects(_g9_log(100, 2))["unexplained"] is False
    assert (*f2.DATA_DEFECT_REASONS, "TP_DATA_DEFECT") == f1.DATA_DEFECT_REASONS


def test_family_trials_and_compare_use_the_one_label_set() -> None:
    from vektorix.backtest import family_trials as ft

    assert ft.DATA_DEFECT_REASONS is f1.DATA_DEFECT_REASONS


# ------------------------------------------------------------------------------------------------------ F3


def test_f3_late_open_exactly_five_minutes_passes_one_millisecond_more_does_not() -> None:
    log, _ = t3.case([(MIN, t3.BASE + 900)], rng_pts=300, open_age_ms=300_000)
    assert t3.last_day(log)[9] == "ENTRY"
    log, _ = t3.case([(MIN, t3.BASE + 900)], rng_pts=300, open_age_ms=300_001)
    assert t3.last_day(log)[9:] == ("NO_SIGNAL", "NO_OPEN")


def test_f3_long_side_threshold_uses_ceil() -> None:
    # m = 3/2, M20s = 301: 451.5 -> 452 on BOTH sides
    log, _ = t3.case([(MIN, t3.BASE - 451)], m=1.5, rng_pts=301)
    assert t3.last_day(log)[9:] == ("NO_SIGNAL", "NO_TRIGGER")
    log, _ = t3.case([(MIN, t3.BASE - 452), (2 * MIN, t3.BASE - 440)], m=1.5, rng_pts=301)
    assert t3.last_day(log)[9] == "ENTRY" and next(e for e in log.events if e[2] == "ENTRY")[3] == "L"
    log, _ = t3.case([(MIN, t3.BASE + 451)], m=1.5, rng_pts=301)
    assert t3.last_day(log)[9:] == ("NO_SIGNAL", "NO_TRIGGER")


def test_f3_stop_distance_rounds_half_up() -> None:
    log, _ = t3.case([(MIN, t3.BASE + 301), (2 * MIN, t3.BASE + 290)], rng_pts=301)  # m = 1: D = (301 + 1) // 2 = 151
    entry = next(e for e in log.events if e[2] == "ENTRY")
    assert entry[5] - entry[4] == 151
    log, _ = t3.case([(MIN, t3.BASE + 452), (2 * MIN, t3.BASE + 440)], m=1.5, rng_pts=301)  # (903 + 2) // 4 = 226 (225.75 half up)
    entry = next(e for e in log.events if e[2] == "ENTRY")
    assert entry[5] - entry[4] == 226


def test_f3_l3_boundary_d_105_trades_104_is_skipped() -> None:
    log, _ = t3.case([(MIN, t3.BASE + 210), (2 * MIN, t3.BASE + 200)], rng_pts=210)  # D = (210 + 1) // 2 = 105
    assert t3.last_day(log)[9:] == ("ENTRY", "SIGNAL")
    log, _ = t3.case([(MIN, t3.BASE + 208), (2 * MIN, t3.BASE + 200)], rng_pts=208)  # D = 104
    assert t3.last_day(log)[9:] == ("SKIP", "SKIPPED_COST")


def _history_run(first_minutes: int):  # type: ignore[no-untyped-def]
    """21 days; day 0 has ``first_minutes`` session ticks (one a minute), days 1..19 360, day 20 an open tick and one tick."""
    days = t3.weekdays(date(2016, 6, 1), 21)
    ticks: list[tuple[int, int]] = [(days[0].t0_ms + i * MIN, t3.BASE + (300 if i % 2 else 0)) for i in range(first_minutes)]
    for d in days[1:20]:
        ticks += t3.history_day(d, 300)
    ticks += [(days[20].t0_ms - MIN, t3.BASE), (days[20].t0_ms + MIN, t3.BASE + 10)]
    ts = np.array([t for t, _ in ticks], dtype=np.int64)
    bid = np.array([b for _, b in ticks], dtype=np.int64)
    return f3.run(ts, bid, bid + t3.SPREAD, days, t3.SPEC, f3.Variant.of(1.0))


def test_f3_session_with_exactly_300_distinct_minutes_enters_the_history_299_does_not() -> None:
    assert _history_run(300).days[20][9:] == ("NO_SIGNAL", "NO_TRIGGER")
    assert _history_run(299).days[20][9:] == ("NO_SIGNAL", "WARMUP_M20")


def test_f3_own_session_range_is_never_in_its_own_median() -> None:
    days = t3.weekdays(date(2016, 6, 1), 21)
    ticks: list[tuple[int, int]] = []
    for i, d in enumerate(days[:20]):
        ticks += t3.history_day(d, 101 + i)  # ranges 101 .. 120: median (110 + 111 + 1) // 2 = 111
    d = days[20]
    ticks += [(d.t0_ms - MIN, t3.BASE), (d.t0_ms + MIN, t3.BASE + 5000), (d.exit_ms, t3.BASE + 5000)]
    ts = np.array([t for t, _ in ticks], dtype=np.int64)
    bid = np.array([b for _, b in ticks], dtype=np.int64)
    log = f3.run(ts, bid, bid + t3.SPREAD, days, t3.SPEC, f3.Variant.of(1.0))
    assert t3.last_day(log)[7] == 111.0


def test_f3_ticks_stamped_exactly_t0_never_trigger() -> None:
    """D-109 (audit L-6): ``O`` is the LAST tick at or before ``t0``; an earlier tick with the same stamp is only a statistic."""
    days = t3.weekdays(date(2016, 6, 1), 21)
    ticks: list[tuple[int, int]] = []
    for d in days[:20]:
        ticks += t3.history_day(d, 300)
    d = days[20]
    ticks += [(d.t0_ms, t3.BASE + 900), (d.t0_ms, t3.BASE), (d.t0_ms + MIN, t3.BASE + 10), (d.exit_ms, t3.BASE + 10)]  # two ticks at t0
    ts = np.array([t for t, _ in ticks], dtype=np.int64)
    bid = np.array([b for _, b in ticks], dtype=np.int64)
    log = f3.run(ts, bid, bid + t3.SPREAD, days, t3.SPEC, f3.Variant.of(1.0))
    row = t3.last_day(log)
    assert row[2] == t3.BASE and row[3] == 3 and row[9:] == ("NO_SIGNAL", "NO_TRIGGER"), "O = the last tick at t0; no trigger on the first"
    ticks[-3:-3] = []  # the same day, a later tick far away triggers
    ticks[-2] = (d.t0_ms + MIN, t3.BASE + 900)
    ts = np.array([t for t, _ in ticks], dtype=np.int64)
    bid = np.array([b for _, b in ticks], dtype=np.int64)
    assert t3.last_day(f3.run(ts, bid, bid + t3.SPREAD, days, t3.SPEC, f3.Variant.of(1.0)))[9] == "ENTRY"


# ------------------------------------------------------------------------------------------------------ calendar


@pytest.mark.parametrize(("entry", "symbol", "expected"), [
    (date(2018, 12, 24), "EURUSD", True),   # 25 December (Tuesday) after a Monday entry
    (date(2018, 12, 25), "EURUSD", False),  # the entry date itself is not "between"
    (date(2018, 12, 31), "EURUSD", True),   # 1 January (Tuesday)
    (date(2019, 12, 23), "EURUSD", True),   # FX 24 December
    (date(2019, 12, 30), "EURUSD", True),   # FX 31 December
    (date(2019, 12, 24), "GBPUSD", True),   # entry on 24 December: 25 December (Wednesday) still follows
    (date(2018, 12, 17), "EURUSD", False),  # no closure in the week
    (date(2016, 11, 21), "XAUUSD", True),   # Thanksgiving Thursday and the Friday after
    (date(2016, 11, 21), "EURUSD", False),  # FX trades on US holidays
    (date(2016, 3, 21), "XAUUSD", True),    # Good Friday 2016-03-25
    (date(2016, 3, 21), "EURUSD", False),
    (date(2020, 6, 29), "XAUUSD", True),    # 4 July 2020 is a Saturday: observed on Friday 3 July
    (date(2020, 6, 29), "EURUSD", False),
    (date(2021, 7, 5), "XAUUSD", False),    # observed Monday 5 July 2021 is the entry date itself
    (date(2021, 6, 28), "XAUUSD", False),   # ... and not inside the week before
    (date(2016, 12, 19), "EURUSD", False),  # 25 December 2016 is a Sunday: not a weekday closure (observed days are not closures here)
    (date(2016, 12, 19), "XAUUSD", False),
    (date(2019, 7, 1), "XAUUSD", True),     # Thursday 4 July
])
def test_holiday_week(entry: date, symbol: str, expected: bool) -> None:
    assert f4.holiday_week(entry, symbol) is expected


def test_holiday_week_entry_and_friday_boundaries() -> None:
    # the entry date is excluded (d > entry) and the Friday is included (d <= friday)
    assert not f4.holiday_week(date(2019, 12, 25), "EURUSD")  # entry on 25 December itself, Friday 27 December is open
    assert f4.holiday_week(date(2019, 12, 24), "XAUUSD")  # 25 December follows an entry on the 24th
    assert f4.holiday_week(date(2020, 12, 28), "EURUSD") is True  # Friday 1 January 2021 is the Friday of that week


def test_observed_rule_saturday_to_friday_sunday_to_monday() -> None:
    assert w._observed(date(2020, 7, 4)) == date(2020, 7, 3)
    assert w._observed(date(2021, 7, 4)) == date(2021, 7, 5)
    assert w._observed(date(2019, 7, 4)) == date(2019, 7, 4)
    assert date(2020, 7, 3) in w.us_early_close_days(2020) and date(2020, 7, 4) not in w.us_early_close_days(2020)
    assert date(2021, 7, 5) in w.us_early_close_days(2021) and date(2021, 7, 4) not in w.us_early_close_days(2021)


def test_known_closures_lists() -> None:
    assert f4.known_closures("EURUSD", 2019) == {date(2019, 1, 1), date(2019, 12, 24), date(2019, 12, 25), date(2019, 12, 31)}
    assert date(2016, 11, 24) in f4.known_closures("XAUUSD", 2016) and date(2016, 11, 24) not in f4.known_closures("EURUSD", 2016)
    assert w.good_friday(2016) == date(2016, 3, 25) and w.good_friday(2021) == date(2021, 4, 2)
    assert date(2016, 3, 25) in f4.known_closures("XAUUSD", 2016) and date(2016, 3, 25) not in f4.known_closures("GBPUSD", 2016)


def test_make_day_refuses_a_scheduled_full_closure() -> None:
    with pytest.raises(ValueError, match="scheduled full closure"):
        w.make_day(date(2016, 3, 25), "XAUUSD")
    from vektorix.backtest import f1_windows as fw

    with pytest.raises(ValueError, match="scheduled full closure"):
        fw.make_day(date(2016, 3, 25), "XAUUSD")
    assert w.make_day(date(2016, 3, 25), "EURUSD").exit_ms > w.make_day(date(2016, 3, 25), "EURUSD").t0_ms  # other symbols trade
    assert w.make_day(date(2016, 3, 25)).day_key == "2016-03-25"
    assert "2016-03-25" not in {r.day_key for r in w.build_days(["2016-03"], symbol="XAUUSD")}  # build_days filters as before
    assert "2016-03-25" not in {r.day_key for r in fw.build_days(["2016-03"], symbol="XAUUSD")}


# ------------------------------------------------------------------------------------------------------ F4: calendar exit, lateness


def _uptrend_days() -> tuple[list[w.Day], list[int]]:
    days = t4.table(date(2016, 5, 2), 30)
    return days, [t4.BASE + 40 * i for i in range(30)]


def test_f4_week_exit_is_the_calendar_friday_even_if_the_table_has_no_friday() -> None:
    days, _ = _uptrend_days()
    friday = date(2016, 6, 3)
    thinned = [d for d in days if d.day_key != friday.isoformat()]  # the catalogue closed that Friday: it is not in the table
    iso = friday.isocalendar()
    assert f4.week_exits(thinned, "EURUSD")[(iso[0], iso[1])] == w.make_day(friday, "EURUSD").exit_ms
    assert f4.week_exits(days, "EURUSD") == f4.week_exits(thinned, "EURUSD") or len(thinned) == len(days) - 1
    assert f4.week_exit_ms(date(2016, 6, 1), "EURUSD") == w.make_day(friday, "EURUSD").exit_ms  # from any weekday of the week


def test_f4_the_position_leaves_on_the_calendar_friday_with_a_thinned_table() -> None:
    days, closes = _uptrend_days()
    ts, bid, ask = t4.bars(days, closes)
    friday = date(2016, 6, 3)
    full = f4.run(ts, bid, ask, days, t4.spec(), f4.Variant.of(10))
    thinned_days = [d for d in days if d.day_key != friday.isoformat()]
    thin = f4.run(ts, bid, ask, thinned_days, t4.spec(), f4.Variant.of(10))
    exit_full = next(e for e in full.events if e[2] == "EXIT")
    exit_thin = next(e for e in thin.events if e[2] == "EXIT")
    assert exit_thin[1] == exit_full[1] == w.make_day(friday, "EURUSD").exit_ms, "Friday's tick at its calendar exit, not Thursday's"


def test_f4_gold_good_friday_week_falls_back_to_thursday() -> None:
    gf = w.good_friday(2016)
    assert f4.week_exit_ms(date(2016, 3, 21), "XAUUSD") == w.make_day(gf - timedelta(days=1), "XAUUSD").exit_ms
    assert f4.week_exit_ms(date(2016, 3, 21), "EURUSD") == w.make_day(gf, "EURUSD").exit_ms


def _shift(ts: np.ndarray, at: int, delta: int) -> np.ndarray:
    out = ts.copy()
    out[int(np.flatnonzero(ts == at)[0])] = at + delta
    return out


@pytest.mark.parametrize(("delta", "label"), [(0, "TIME_EXIT"), (300_000, "TIME_EXIT"), (300_001, "DATA_DEFECT")])
def test_f4_time_exit_lateness_to_the_millisecond(delta: int, label: str) -> None:
    days, closes = _uptrend_days()
    ts, bid, ask = t4.bars(days, closes)
    friday = date(2016, 6, 3)
    fri = next(d for d in days if d.day_key == friday.isoformat())
    ts = _shift(ts, fri.exit_ms, delta)
    log = f4.run(ts, bid, ask, days, t4.spec(), f4.Variant.of(10))  # no in_gap: lateness alone decides
    first_exit = next(e for e in log.events if e[2] == "EXIT")
    assert first_exit[7] == label and first_exit[1] == fri.exit_ms + delta


@pytest.mark.parametrize(("delta", "label"), [(300_001, "SIGNAL_EXIT"), (300_002, "DATA_DEFECT")])
def test_f4_signal_exit_lateness_counts_from_the_reopen(delta: int, label: str) -> None:
    """Forex reopen = rollover + 1 ms; the first tick after the close at +300 001 ms is exactly 5:00.000 late."""
    days = t4.table(date(2016, 5, 2), 30)
    closes = [t4.BASE + 5 * i for i in range(21)] + [t4.BASE + 5 * 20 - 100] * 9
    ts, bid, ask = t4.bars(days, closes)
    ts = _shift(ts, days[21].rollover_ms + 2 * MIN, delta - 2 * MIN)
    log = f4.run(ts, bid, ask, days, t4.spec(), f4.Variant.of(10))
    ex = next(e for e in log.events if e[2] == "EXIT")
    assert ex[7] == label and ex[1] == days[21].rollover_ms + delta


def test_f4_a_stop_through_a_catalogue_gap_is_never_relabelled_and_in_gap_is_not_used_for_labels() -> None:
    days, closes = _uptrend_days()
    crash = days[21].rollover_ms - 5 * 3_600_000
    ts, bid, ask = t4.bars(days, closes, {21: [(crash, t4.BASE - 5000)]})
    log = f4.run(ts, bid, ask, days, t4.spec(), f4.Variant.of(10), in_gap=lambda a, b: a < crash <= b)  # a blocking gap right before the stop tick
    exits = [e for e in log.events if e[2] == "EXIT"]
    assert exits[0][7] == "SL" and exits[0][1] == crash
    assert not any(e[7] == "SL_DATA_DEFECT" for e in exits)
    log2 = f4.run(ts, bid, ask, days, t4.spec(), f4.Variant.of(10), in_gap=lambda a, b: a >= 0)  # all exits sit inside a 'gap' of the old kind
    assert all(e[7] != "DATA_DEFECT" for e in log2.events if e[2] == "EXIT"), "a gap alone never labels; the exit ticks are on time"
    assert f4.DATA_DEFECT_REASONS == ("DATA_DEFECT",)
