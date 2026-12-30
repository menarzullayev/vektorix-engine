from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from vektorix.adapters.news.calendar_lag import (
    Expected,
    Release,
    clock,
    first_seen,
    releases,
    running,
    timetable,
)
from vektorix.adapters.news.calendar_lag import verdict as judge

pytestmark = pytest.mark.unit
HEAD = "kind\tseen_utc\tscheduled_utc\tvalue_id\tevent_id\tcurrency\timportance\tactual\tforecast\tprevious\trevised\tname\n"
T0 = datetime(2027, 1, 4, 13, 0, tzinfo=UTC)
ALWAYS = [(T0 - timedelta(days=1), T0 + timedelta(days=9))]


def row(seen: str, scheduled: str, vid: int, actual: str, currency: str = "USD", importance: int = 3, name: str = 'CPI "core"') -> str:
    day = "2026-12-30T"
    return f"value\t{day}{seen}+00:00\t{day}{scheduled}+00:00\t{vid}\t7\t{currency}\t{importance}\t{actual}\t1.0\t1.0\t\t{name}\n"


def test_only_the_first_actual_of_a_release_inside_the_run_counts(tmp_path: Path) -> None:
    f = tmp_path / "c.csv"
    f.write_text(
        HEAD + "heartbeat\t2026-12-30T13:00:00+00:00\t\t1\t0\t\t1\t\t\t\t\tpolls\n"
        + row("13:10:00", "13:30:00", 1, "")  # a new forecast
        + row("13:30:07", "13:30:00", 1, "2.5") + row("13:40:00", "13:30:00", 1, "2.6")  # figure, then a correction
        + row("13:05:00", "12:30:00", 2, "1.0")  # released before the run
        + row("13:31:00", "13:30:00", 3, "9", currency="JPY"), "utf-8")
    assert [(r.value_id, r.delay_s, r.name) for r in releases([f])] == [("1", 7.0, 'CPI "core"'), ("3", 60.0, 'CPI "core"')]


def test_server_clock(tmp_path: Path) -> None:
    f = tmp_path / "c.csv"
    f.write_text(HEAD + "".join(f"clock\t2026-12-30T13:0{n}:00+00:00\t\t50\t7200\t\t0\t{v}\t\t\t\tticks\n" for n, v in enumerate(("-0.080", "0.100", "0.020"))), "utf-8")
    assert "zone [7200] s, minus PC median +0.020 s, -0.080 to +0.100 s (3 readings)" in clock([f])
    assert releases([f]) == [] and "not measured" in clock([])


# --- the judged sample
def expected(n: int, hour: float | None = None) -> Expected:
    return Expected(str(n), "USD", T0 + timedelta(hours=n if hour is None else hour))


def verdict(plan: list[Expected], found: dict[Expected, float], periods: list[tuple[datetime, datetime]] = ALWAYS, older: list[Release] | None = None) -> str:
    return judge(plan, {e.value_id: e.scheduled + timedelta(seconds=d) for e, d in found.items()}, periods, older or [])


def result(text: str) -> str:
    return text.split("\n")[0].rsplit(": ", 1)[1]


def test_a_figure_that_never_came_or_came_late_is_endlessly_late() -> None:
    plan = [expected(n) for n in range(20)]
    on_time = dict.fromkeys(plan, 5.0)
    assert "never: 0; FINAL 2027-01-05 08:02: PASSED" in verdict(plan, on_time)
    assert "never: 2; FINAL 2027-01-05 08:02: FAILED" in verdict(plan, dict.fromkeys(plan[2:], 5.0))
    assert "never: 2; FINAL 2027-01-05 08:02: FAILED" in verdict(plan, {**on_time, plan[0]: 121.0, plan[1]: 80_000.0})
    assert "never: 1; FINAL 2027-01-05 08:02: PASSED" in verdict(plan, {**on_time, plan[0]: 121.0})  # one of 20 is inside the 10 %


def test_the_delay_runs_from_the_timetable_when_mt5_moves_the_time(tmp_path: Path) -> None:
    """The auditor's case: five figures arrive 50 minutes late in rows whose scheduled time was moved to the arrival."""
    plan = [expected(n) for n in range(20)]
    lines = []
    for n, e in enumerate(plan):
        moved = e.scheduled + timedelta(minutes=50 if n < 5 else 0)
        lines.append(f"value\t{(moved + timedelta(seconds=5)).isoformat()}\t{moved.isoformat()}\t{e.value_id}\t7\tUSD\t3\t1.0\t1.0\t\t\tx\n")
    f = tmp_path / "calendar_1.csv"
    f.write_text(HEAD + f"heartbeat\t{T0.isoformat()}\t\t1\t0\t\t1\t306\t\t\t\tpolls\n" + "".join(lines), "utf-8")
    text = judge(plan, first_seen([f]), ALWAYS, releases([f]))
    assert "never: 5; FINAL" in text and result(text) == "FAILED"
    assert "older rule: median 5 s" in text  # the arrived rows alone would have looked fine


def test_a_late_arrival_after_the_verdict_changes_nothing() -> None:
    plan = [expected(n) for n in range(20)]
    found = dict.fromkeys(plan[1:], 5.0)
    assert verdict(plan, {**found, plan[0]: 80_000.0}) == verdict(plan, found)


def test_figures_due_in_the_last_two_minutes_stay_out_even_if_they_came() -> None:
    plan = [expected(n) for n in range(20)]
    on_time = dict.fromkeys(plan, 5.0)
    just_after = Expected("99", "EUR", plan[-1].scheduled + timedelta(seconds=60))
    assert verdict([*plan, just_after], {**on_time, just_after: 1.0}).startswith("20 figures at 20 moments")
    assert verdict([*plan, Expected("98", "EUR", plan[-1].scheduled)], on_time).startswith("21 figures at 21 moments")


def test_both_counts_are_needed() -> None:
    crowded = [expected(n, n % 7) for n in range(40)]
    assert "needed for a verdict" in verdict(crowded, {})
    assert "FINAL 2027-01-04 20:02: FAILED" in verdict([*crowded, expected(40, 7)], {})
    assert "nothing to judge yet" in verdict([], {}, [])


@pytest.mark.parametrize(("off", "expected_result"), [(2, "PASSED"), (3, "NOT ACCEPTED, too much was not measured")])
def test_time_with_the_script_off_is_not_judged_but_limited_to_ten_percent(off: int, expected_result: str) -> None:
    plan = [expected(n) for n in range(30)]
    gap = [(T0 - timedelta(hours=1), T0 + timedelta(hours=4, minutes=30)), (T0 + timedelta(hours=4 + off, minutes=30), T0 + timedelta(days=9))]
    text = verdict(plan, dict.fromkeys(plan, 5.0), gap)
    assert text.startswith(f"20 figures at 20 moments, {off} not measured") and result(text) == expected_result
    assert result(verdict(plan, {}, gap)) == "FAILED"  # a failure stays a failure


def test_a_gap_after_the_verdict_does_not_change_it() -> None:
    plan = [expected(n) for n in range(40)]
    gap = [(T0 - timedelta(hours=1), T0 + timedelta(hours=20)), (T0 + timedelta(hours=35), T0 + timedelta(days=9))]
    assert verdict(plan, dict.fromkeys(plan, 5.0), gap) == verdict(plan, dict.fromkeys(plan, 5.0))


def test_a_failure_of_the_older_rule_that_was_final_first_stays_a_failure() -> None:
    old = [Release(f"o{n}", "GBP", 2, "no forecast", T0 + timedelta(minutes=n), 50) for n in range(20)]
    plan = [expected(n) for n in range(1, 21)]
    assert result(verdict(plan, dict.fromkeys(plan, 5.0), older=old)) == "FAILED"
    later = [Release(r.value_id, r.currency, 2, r.name, r.scheduled + timedelta(days=5), r.delay_s) for r in old]
    assert result(verdict(plan, dict.fromkeys(plan, 5.0), older=later)) == "PASSED"


# --- its two sources
def test_timetable(tmp_path: Path) -> None:
    head = "exported_utc\tscheduled_utc\tvalue_id\tevent_id\tcurrency\timportance\ttime_mode\tforecast\tname\n"

    def line(exported: str, due: str, vid: int, currency: str = "USD", importance: int = 2, forecast: int = 1, mode: str = "DATETIME") -> str:
        return f"2027-01-04T{exported}+00:00\t2027-01-04T{due}+00:00\t{vid}\t7\t{currency}\t{importance}\tCALENDAR_TIMEMODE_{mode}\t{forecast}\tx\n"

    (tmp_path / "s1.csv").write_text(head + line("10:00:00", "13:30:00", 1, forecast=0) + line("10:00:00", "09:00:00", 2) + line("10:00:00", "13:30:00", 3)
        + line("10:00:00", "13:30:00", 4, currency="JPY") + line("10:00:00", "13:30:00", 5, importance=1) + line("10:00:00", "13:30:00", 6, mode="TENTATIVE"), "utf-8")
    (tmp_path / "s2.csv").write_text(head + line("13:22:00", "13:30:00", 1) + line("13:22:00", "14:00:00", 3) + line("14:22:00", "14:00:00", 3, forecast=0)
        + line("14:22:00", "09:00:00", 2, forecast=0), "utf-8")
    assert {e.value_id: f"{e.scheduled:%H:%M}" for e in timetable(tmp_path.glob("s*.csv"))} == {"1": "13:30", "2": "09:00", "3": "14:00"}


def test_a_time_moved_after_it_had_passed_does_not_excuse_the_delay(tmp_path: Path) -> None:
    def line(exported: str, due: str) -> str:
        return f"2027-01-04T{exported}+00:00\t2027-01-04T{due}+00:00\t1\t7\tUSD\t2\tCALENDAR_TIMEMODE_DATETIME\t1\tx\n"

    f = tmp_path / "schedule_1.csv"
    head = "exported_utc\tscheduled_utc\tvalue_id\tevent_id\tcurrency\timportance\ttime_mode\tforecast\tname\n"
    f.write_text(head + line("12:22:00", "13:00:00") + line("13:22:00", "13:50:00") + line("14:22:00", "13:50:00"), "utf-8")
    (figure,) = timetable([f])
    assert figure.scheduled == T0  # 13:00
    assert "never: 1" in judge([figure], {"1": T0 + timedelta(minutes=50, seconds=5)}, ALWAYS, [])
    f.write_text(head + line("12:22:00", "13:00:00") + line("12:52:00", "13:50:00") + line("13:22:00", "14:10:00"), "utf-8")
    assert [e.scheduled for e in timetable([f])] == [T0 + timedelta(minutes=70)]  # moved in good time, twice


def test_a_lost_connection_counts_as_running_and_makes_figures_late(tmp_path: Path) -> None:
    def beat(minute: int, connected: int = 1, change: str = "306") -> str:
        return f"heartbeat\t{(T0 + timedelta(minutes=minute)).isoformat()}\t\t1\t0\t\t{connected}\t{change}\t\t\t\tpolls\n"

    a, b, first_version = tmp_path / "a.csv", tmp_path / "b.csv", tmp_path / "c.csv"
    a.write_text(HEAD + beat(0) + beat(5, connected=0) + beat(65, connected=0) + beat(125), "utf-8")  # an hour of silence, too
    b.write_text(HEAD + beat(200) + beat(205, change="0"), "utf-8")
    first_version.write_text(HEAD + beat(-60, change="") + beat(-30, change=""), "utf-8")
    periods = running([a, b, first_version])
    assert [((x - T0).total_seconds() / 60, (y - T0).total_seconds() / 60) for x, y in periods] == [(0, 125), (200, 205)]
    text = verdict([expected(1), expected(2, 2.5)], {}, periods)
    assert text.startswith("1 figures at 1 moments, 1 not measured") and "never: 1" in text


def test_first_seen_takes_the_earliest_file(tmp_path: Path) -> None:
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text(HEAD + row("13:30:07", "13:30:00", 1, "2.5"), "utf-8")
    b.write_text(HEAD + row("13:29:00", "13:30:00", 1, "") + row("14:00:00", "13:30:00", 1, "2.6"), "utf-8")
    assert first_seen([b, a]) == {"1": datetime(2026, 12, 30, 13, 30, 7, tzinfo=UTC)}
