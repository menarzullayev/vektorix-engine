"""F2 day table: London windows with DST, holiday closures (TQ-4), CSV, tier-B guard, DST audit against a hand-written list."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from vektorix.backtest import f2_windows as w

CATALOG = Path("<PROJECT_ROOT>/data/reports/gaps_catalog.json")

# UK clock changes written by hand: last Sunday of March (clocks forward) and of October (clocks back), both at 01:00 UTC.
UK_DST = {
    2016: (date(2016, 3, 27), date(2016, 10, 30)),
    2017: (date(2017, 3, 26), date(2017, 10, 29)),
    2018: (date(2018, 3, 25), date(2018, 10, 28)),
    2019: (date(2019, 3, 31), date(2019, 10, 27)),
    2020: (date(2020, 3, 29), date(2020, 10, 25)),
    2021: (date(2021, 3, 28), date(2021, 10, 31)),
}


def utc_ms(y: int, mo: int, d: int, h: int, mi: int = 0) -> int:
    return int(datetime(y, mo, d, h, mi, tzinfo=UTC).timestamp()) * 1000


def test_winter_and_summer_rows_are_hand_checked() -> None:
    win = w.make_day(date(2016, 1, 4))  # GMT: London = UTC
    # v0.4 (A-1) adds the rollover column: 17:00 EST = 22:00 UTC in the New York winter, 17:00 EDT = 21:00 UTC in summer
    assert win == w.Day("2016-01-04", utc_ms(2016, 1, 4, 8), utc_ms(2016, 1, 4, 9), utc_ms(2016, 1, 4, 20, 45), 0,
                        utc_ms(2016, 1, 4, 22))
    summ = w.make_day(date(2016, 7, 4))  # BST: London 08:00 = 07:00 UTC
    assert summ == w.Day("2016-07-04", utc_ms(2016, 7, 4, 7), utc_ms(2016, 7, 4, 8), utc_ms(2016, 7, 4, 20, 45), 60,
                         utc_ms(2016, 7, 4, 21))
    assert summ.t1_ms - summ.t0_ms == 3_600_000


def test_dst_transition_weeks() -> None:
    assert w.make_day(date(2016, 3, 25)).dst_offset_min == 0 and w.make_day(date(2016, 3, 28)).dst_offset_min == 60
    assert w.make_day(date(2016, 10, 28)).dst_offset_min == 60 and w.make_day(date(2016, 10, 31)).dst_offset_min == 0
    fri, mon = w.make_day(date(2016, 3, 25)), w.make_day(date(2016, 3, 28))
    assert mon.t0_ms - fri.t0_ms == 3 * 86_400_000 - 3_600_000, "Monday's window starts one UTC hour earlier"


def test_dst_audit_2016_2021_against_the_hand_written_list() -> None:
    n = 0
    d = date(2016, 1, 1)
    while d < date(2022, 1, 1):
        if d.weekday() < 5:
            spring, autumn = UK_DST[d.year]
            expected = 60 if spring <= d < autumn else 0
            row = w.make_day(d)
            midnight = int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp()) * 1000
            assert row.dst_offset_min == expected, d
            assert row.t0_ms == midnight + (8 * 60 - expected) * 60_000, d
            assert row.t1_ms == row.t0_ms + 3_600_000 and row.exit_ms == midnight + (20 * 60 + 45) * 60_000, d
            n += 1
        d += timedelta(days=1)
    assert n == 1566, n  # weekdays of 2016..2021: 261 + 260 + 261 + 261 + 262 + 261


def test_hand_written_dst_dates_are_last_sundays() -> None:
    for year, (spring, autumn) in UK_DST.items():
        assert spring.weekday() == 6 and autumn.weekday() == 6
        assert spring.year == autumn.year == year and spring.month == 3 and autumn.month == 10
        assert (spring + timedelta(days=7)).month == 4 and (autumn + timedelta(days=7)).month == 11


# US clock changes written by hand: second Sunday of March (clocks forward) and first Sunday of November (back)
US_DST = {2016: (date(2016, 3, 13), date(2016, 11, 6)), 2017: (date(2017, 3, 12), date(2017, 11, 5)),
          2018: (date(2018, 3, 11), date(2018, 11, 4)), 2019: (date(2019, 3, 10), date(2019, 11, 3)),
          2020: (date(2020, 3, 8), date(2020, 11, 1)), 2021: (date(2021, 3, 14), date(2021, 11, 7))}


def test_rollover_follows_new_york_not_london() -> None:
    """A-1: rollover 17:00 New York = 21:00 UTC while the US is on summer time, else 22:00 UTC, on EVERY weekday of 2016..2021
    (hand-written US dates), including the weeks where London and New York clocks differ."""
    n = 0
    d = date(2016, 1, 1)
    while d < date(2022, 1, 1):
        if d.weekday() < 5:
            spring, autumn = US_DST[d.year]
            midnight = int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp()) * 1000
            want = midnight + (21 if spring <= d < autumn else 22) * 3_600_000
            assert w.make_day(d).rollover_ms == want, d
            n += 1
        d += timedelta(days=1)
    assert n == 1566
    # London on GMT, New York already on summer time (2016-03-14..25 and 2016-10-31..11-04): the rollover is 21:00 UTC
    for key in ("2016-03-14", "2016-03-25", "2016-10-31", "2016-11-04"):
        d_ = w.make_day(date.fromisoformat(key))
        assert d_.dst_offset_min == 0 and d_.rollover_ms - d_.t0_ms == 13 * 3_600_000, key
    assert w.make_day(date(2016, 11, 7)).rollover_ms - w.make_day(date(2016, 11, 7)).t0_ms == 14 * 3_600_000


def test_rollover_column_is_the_instant_the_swap_model_uses() -> None:
    """The table's rollover is one of ``costs.rollovers`` for its own date, and the exit is always before it."""
    from datetime import UTC as _utc
    from datetime import datetime as _dt

    from vektorix.backtest import costs

    days = w.build_days(["2016-03", "2016-10", "2016-11"])
    times, _weights = costs.rollovers(days[0].t0_ms, days[-1].exit_ms + 2 * 86_400_000)
    assert all(d.rollover_ms in times and d.exit_ms < d.rollover_ms for d in days)
    # same UTC date as the day itself (17:00 New York is 21:00 or 22:00 UTC, never the next date)
    assert all(_dt.fromtimestamp(d.rollover_ms / 1000, _utc).date().isoformat() == d.day_key for d in days)


def test_build_days_keeps_monday_to_friday_only() -> None:
    days = w.build_days(["2016-02"])
    assert len(days) == 21 and days[0].day_key == "2016-02-01" and days[-1].day_key == "2016-02-29"
    assert all(date.fromisoformat(d.day_key).weekday() < 5 for d in days)
    assert next(d.day_key for d in w.build_days(["2016-03", "2016-02"])) == "2016-02-01", "months are sorted"
    assert [d.day_key for d in w.build_days(["2016-02", "2016-02"])] == [d.day_key for d in days], "no duplicate month"


def test_closure_rule_boundaries() -> None:
    d = w.make_day(date(2016, 5, 9))
    assert w.covered_by_closure(d, [(d.t0_ms - 1000, d.t0_ms + 1)]), "closed for one ms of the span"
    assert not w.covered_by_closure(d, [(d.t0_ms - 1000, d.t0_ms)]), "the first tick after the closure is t0 itself"
    assert w.covered_by_closure(d, [(d.exit_ms - 1, d.exit_ms + 1000)])
    assert not w.covered_by_closure(d, [(d.exit_ms, d.exit_ms + 1000)]), "closure starts at the exit tick: day unaffected"
    assert w.covered_by_closure(d, [(d.t0_ms - 10**9, d.exit_ms + 10**9)]), "a long closure around the day"
    assert w.covered_by_closure(d, [(d.t0_ms + 3_600_000, d.t0_ms + 7_200_000)]), "closed after the window but before the exit"
    assert not w.covered_by_closure(d, [])


def test_holiday_day_is_removed_from_the_table() -> None:
    closure = [(utc_ms(2016, 12, 23, 21), utc_ms(2016, 12, 27, 0, 1))]
    keys = [d.day_key for d in w.build_days(["2016-12"], closure)]
    assert "2016-12-23" in keys, "Friday: the closure starts after its 20:45 exit"
    assert "2016-12-26" not in keys and "2016-12-27" in keys
    assert len(keys) == 22 - 1


def test_catalogue_closures_remove_the_christmas_and_new_year_mondays() -> None:
    if not CATALOG.exists():
        pytest.skip("gaps catalogue not available")
    cat = json.loads(CATALOG.read_text(encoding="utf-8"))
    for sym in ("EURUSD", "GBPUSD", "XAUUSD"):
        closures = w.holiday_closures(cat, sym)
        assert closures and all(isinstance(a, int) and a < b for a, b in closures)
        full = {d.day_key for d in w.build_days(["2016-12", "2017-01"])}
        cut = {d.day_key for d in w.build_days(["2016-12", "2017-01"], closures)}
        assert full - cut == {"2016-12-26", "2017-01-02"}, sym


def test_csv_round_trip_and_header(tmp_path: Path) -> None:
    days = w.build_days(["2016-03"])
    path = tmp_path / "windows.csv"
    w.write_csv(days, path)
    lines = path.read_text(encoding="utf-8").split("\n")
    assert lines[0] == "day_key,t0_ms,t1_ms,exit_ms,dst_offset_min,rollover_ms", "the new column is appended, the others keep their order"
    assert lines[1] == f"2016-03-01,{utc_ms(2016, 3, 1, 8)},{utc_ms(2016, 3, 1, 9)},{utc_ms(2016, 3, 1, 20, 45)},0,{utc_ms(2016, 3, 1, 22)}"
    assert lines[-1] == "" and len(lines) == 1 + len(days) + 1
    assert w.read_csv(path) == days
    assert "\r" not in path.read_text(encoding="utf-8")
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        w.read_csv(bad)
    old = tmp_path / "v03.csv"  # the v0.3 header (no rollover column) is refused, never read with a guessed rollover
    old.write_text("day_key,t0_ms,t1_ms,exit_ms,dst_offset_min\n2016-03-01,1,2,3,0\n", encoding="utf-8")
    with pytest.raises(ValueError):
        w.read_csv(old)


def test_tier_b_guard_refuses_later_months() -> None:
    assert w.assert_tier_b(["2016-01", "2017-03"]) == ["2016-01", "2017-03"]
    for bad in (["2017-04"], ["2015-12"], ["2016-05", "2017-04"], []):
        with pytest.raises(PermissionError):
            w.assert_tier_b(bad)


def test_script_writes_a_table(tmp_path: Path) -> None:
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[2]
    out = tmp_path / "w.csv"
    done = subprocess.run([sys.executable, str(root / "scripts" / "f2_windows.py"), "--symbol", "EURUSD", "--months",
                           "2016-03:2016-04", "--out", str(out)], capture_output=True, text=True, cwd=root, check=False)
    assert done.returncode == 0, done.stderr
    assert len(w.read_csv(out)) == len(w.build_days(["2016-03", "2016-04"]))
    refused = subprocess.run([sys.executable, str(root / "scripts" / "f2_windows.py"), "--symbol", "EURUSD", "--months",
                              "2017-04:2017-05", "--out", str(tmp_path / "x.csv")], capture_output=True, text=True, cwd=root, check=False)
    assert refused.returncode != 0 and not (tmp_path / "x.csv").exists()


# ------------------------------------------------------------------------------------- v0.5 (D-102) scheduled close
def test_us_early_close_calendar_is_rule_based_and_hand_checked() -> None:
    # written by hand from a 2016 / 2017 / 2021 / 2022 calendar
    assert w.us_early_close_days(2016) == frozenset({
        date(2016, 1, 18), date(2016, 2, 15), date(2016, 5, 30), date(2016, 7, 4), date(2016, 9, 5),
        date(2016, 11, 24), date(2016, 11, 25)})  # 24 and 31 December 2016 are Saturdays
    assert w.us_early_close_days(2017) == frozenset({
        date(2017, 1, 16), date(2017, 2, 20), date(2017, 5, 29), date(2017, 7, 4), date(2017, 9, 4),
        date(2017, 11, 23), date(2017, 11, 24)})  # 24 / 31 December 2017 are Sundays
    y21 = w.us_early_close_days(2021)
    assert date(2021, 7, 5) in y21 and date(2021, 12, 24) in y21 and date(2021, 12, 31) in y21, "4 July 2021 is a Sunday"
    assert date(2021, 6, 18) not in y21 and date(2022, 6, 20) in w.us_early_close_days(2022), "Juneteenth only from 2022"
    assert all(d.weekday() < 5 for y in range(2016, 2030) for d in w.us_early_close_days(y))


def test_tier_b_holiday_candidates_of_gold_are_all_in_the_calendar() -> None:
    """Every XAUUSD early close seen in tier B (last tick 17:01..18:44 UTC) is a calendar day (the calendar itself is not
    built from these; this only checks it covers them)."""
    seen = [date(2016, 2, 15), date(2016, 5, 30), date(2016, 7, 4), date(2016, 9, 5), date(2016, 11, 24),
            date(2016, 11, 25), date(2017, 1, 16), date(2017, 2, 20)]
    assert all(d in w.us_early_close_days(d.year) for d in seen)


@pytest.mark.parametrize(("d", "symbol", "exit_hm"), [
    (date(2016, 7, 4), "XAUUSD", (15, 45)),  # US holiday, EDT: 12:00 New York = 16:00 UTC, exit 15:45
    (date(2017, 1, 16), "XAUUSD", (16, 45)),  # US holiday, EST: 17:00 UTC, exit 16:45
    (date(2016, 11, 25), "XAUUSD", (16, 45)),  # Friday after Thanksgiving (EST)
    (date(2016, 7, 5), "XAUUSD", (20, 43)),  # ordinary EDT day: daily break 20:58 UTC, exit 20:43
    (date(2016, 1, 5), "XAUUSD", (20, 45)),  # ordinary EST day: daily break 21:58 UTC, 20:45 is earlier
    (date(2016, 7, 1), "EURUSD", (20, 44)),  # EDT Friday: weekly close 20:59, exit 20:44
    (date(2016, 1, 8), "GBPUSD", (20, 45)),  # EST Friday: weekly close 21:59
    (date(2016, 7, 4), "EURUSD", (20, 45)),  # forex has no holiday early close in the calendar
    (date(2016, 7, 5), "GBPUSD", (20, 45)),  # forex Mon..Thu: no close
    (date(2016, 3, 18), "XAUUSD", (20, 43)),  # US DST began 13 March, UK only 27 March: the US rule decides
])
def test_scheduled_exit_is_fifteen_minutes_before_the_earliest_close(d: date, symbol: str, exit_hm: tuple[int, int]) -> None:
    row = w.make_day(d, symbol)
    assert row.exit_ms == utc_ms(d.year, d.month, d.day, *exit_hm), (d, symbol)
    plain = w.make_day(d)
    assert row._replace(exit_ms=plain.exit_ms) == plain, "only the exit column moves"
    assert row.exit_ms <= plain.exit_ms and row.exit_ms < row.rollover_ms


def test_scheduled_exit_never_comes_before_the_entry_deadline() -> None:
    late_ms = 300_000
    for symbol in w.SYMBOLS:
        for row in w.build_days([f"{y}-{m:02d}" for y in range(2016, 2022) for m in range(1, 13)], symbol=symbol):
            assert row.t1_ms + late_ms < row.exit_ms <= row.t0_ms + 14 * 3_600_000, (symbol, row.day_key)


def test_unknown_symbol_has_no_schedule() -> None:
    with pytest.raises(ValueError):
        w.scheduled_close_ms(date(2016, 7, 4), "USDJPY")
    with pytest.raises(ValueError):
        w.make_day(date(2016, 7, 4), "USDJPY")


def test_build_days_without_symbol_is_the_v04_table() -> None:
    assert all(r.exit_ms == utc_ms(*map(int, r.day_key.split("-")), 20, 45) for r in w.build_days(["2016-07"]))
    moved = [r for r in w.build_days(["2016-07"], symbol="XAUUSD") if r.exit_ms != utc_ms(*map(int, r.day_key.split("-")), 20, 45)]
    assert len(moved) == 21, "every weekday of July 2016 (EDT) exits before 20:45 on gold"


# ------------------------------------------------------------------------- v0.6 calendar (D-105): Good Friday, year end
def test_good_friday_computus_is_hand_checked() -> None:
    assert [w.good_friday(y) for y in range(2016, 2023)] == [
        date(2016, 3, 25), date(2017, 4, 14), date(2018, 3, 30), date(2019, 4, 19), date(2020, 4, 10),
        date(2021, 4, 2), date(2022, 4, 15)]


def test_gold_good_friday_is_a_full_closure_and_leaves_the_table() -> None:
    assert w.scheduled_full_closure(date(2017, 4, 14), "XAUUSD")
    assert not w.scheduled_full_closure(date(2017, 4, 14), "EURUSD") and not w.scheduled_full_closure(date(2017, 4, 7), "XAUUSD")
    assert w.scheduled_close_ms(date(2017, 4, 14), "XAUUSD") == utc_ms(2017, 4, 14, 0)
    gold = {r.day_key for r in w.build_days(["2016-03"], symbol="XAUUSD")}
    fx = {r.day_key for r in w.build_days(["2016-03"], symbol="EURUSD")}
    assert "2016-03-25" not in gold and "2016-03-25" in fx and fx - gold == {"2016-03-25"}
    assert "2016-03-25" in {r.day_key for r in w.build_days(["2016-03"])}, "without a symbol nothing is removed"


@pytest.mark.parametrize(("d", "symbol", "exit_hm"), [
    (date(2021, 12, 24), "EURUSD", (19, 45)),  # 15:00 New York (EST) = 20:00 UTC, exit 19:45
    (date(2021, 12, 31), "GBPUSD", (19, 45)),
    (date(2021, 12, 24), "XAUUSD", (16, 45)),  # gold: US early close 12:00 New York
    (date(2021, 12, 23), "EURUSD", (20, 45)),  # the day before: normal
])
def test_year_end_early_close(d: date, symbol: str, exit_hm: tuple[int, int]) -> None:
    assert w.make_day(d, symbol).exit_ms == utc_ms(d.year, d.month, d.day, *exit_hm)
