"""F4 reference (in-week trend, Friday close): hand-checked synthetic bar series, positive and negative."""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest

from vektorix.backtest import costs as cs
from vektorix.backtest import f2_windows as w
from vektorix.backtest import f4_reference as f4

SPREAD = 10
BASE = 110_000
MIN = 60_000


def table(start: date, n: int) -> list[w.Day]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(w.make_day(d, "EURUSD"))
        d += timedelta(days=1)
    return out


def bars(days: list[w.Day], closes: list[int], extra: dict[int, list[tuple[int, int]]] | None = None,
         reopen_offset_ms: int = 2 * MIN) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per bar: the reopen tick (previous close price), a high (+50) and a low (-50) tick, a tick at the exit instant
    and the close tick one minute before the rollover. ``extra[i]``: more (ts, bid) ticks inside bar ``i``."""
    ticks: list[tuple[int, int]] = []
    prev = closes[0]
    for i, (d, c) in enumerate(zip(days, closes, strict=True)):
        start = days[i - 1].rollover_ms if i else d.rollover_ms - 20 * 3_600_000
        ticks += [(start + reopen_offset_ms, prev), (d.rollover_ms - 6 * 3_600_000, c + 50),
                  (d.rollover_ms - 4 * 3_600_000, c - 50), (d.exit_ms, c), (d.rollover_ms - MIN, c)]  # a tick AT the exit instant
        ticks += (extra or {}).get(i, [])
        prev = c
    ticks.sort()
    ts = np.array([t for t, _ in ticks], dtype=np.int64)
    bid = np.array([b for _, b in ticks], dtype=np.int64)
    return ts, bid, bid + SPREAD


def spec(symbol: str = "EURUSD") -> f4.Spec:
    return f4.make_spec(5, 100_000.0, 7, symbol)


def run(days, closes, n=10, extra=None, symbol="EURUSD", **kw):
    ts, bid, ask = bars(days, closes, extra, **kw)
    return f4.run(ts, bid, ask, days, spec(symbol), f4.Variant.of(n)), ts


def test_atr_is_wilder_in_fixed_point() -> None:
    days = table(date(2016, 6, 1), 25)
    log, _ = run(days, [BASE] * 25)
    atrs = [r[6] for r in log.days]
    assert atrs[:20] == [-1] * 20 and atrs[20] == 100 * f4.FP  # 20 TRs of 100 (the first bar has no TR)
    # a 400-point bar: A = (19 * 100e6 + 400e6 + 10) // 20 = 115e6
    closes = [BASE] * 21 + [BASE + 350]
    log, _ = run(table(date(2016, 6, 1), 22), closes)
    assert log.days[21][5] == 400 and log.days[21][6] == 115 * f4.FP


def test_uptrend_enters_long_on_a_monday_to_wednesday_close_and_leaves_on_friday() -> None:
    days = table(date(2016, 5, 2), 30)
    closes = [BASE + 40 * i for i in range(30)]
    log, _ = run(days, closes)
    entries = [e for e in log.events if e[2] == "ENTRY"]
    assert entries and all(e[3] == "L" for e in entries)
    entry_days = {r[0] for r in log.days if r[8] == "ENTRY"}
    assert all(date.fromisoformat(k).weekday() <= 2 for k in entry_days)
    exits = [e for e in log.events if e[2] == "EXIT"]
    assert exits and all(e[7] == "TIME_EXIT" for e in exits)
    for e in exits:  # the Friday exit tick is the tick at the exit instant (20:44 / 20:45 UTC), exactly on time
        d = datetime.fromtimestamp(e[1] / 1000, tz=UTC).date()
        assert d.weekday() == 4
    # D = 2 x ATR: TR = 100 + 40 -> ... stop below the fill by D
    first = entries[0]
    row = next(r for r in log.days if r[8] == "ENTRY")
    assert first[4] - first[5] == (2 * row[6] + f4.FP // 2) // f4.FP


def test_no_entry_on_thursday_or_friday_and_warmup() -> None:
    days = table(date(2016, 5, 2), 30)
    log, _ = run(days, [BASE + 40 * i for i in range(30)])
    assert all(r[9] == "WARMUP_BARS" for r in log.days[:20])
    assert {r[9] for r in log.days if date.fromisoformat(r[0]).weekday() >= 3 and r[8] == "NO_SIGNAL"} <= {"NOT_ENTRY_DAY", "IN_POSITION", "WARMUP_BARS"}


def test_opposite_signal_closes_without_reversing() -> None:
    days = table(date(2016, 5, 2), 30)
    # a slow rise (R = +50 over 10 bars), entry on Monday days[20]; Tuesday's close drops 100: R < 0 but the stop
    # (2 x ATR ~ 210 below the fill) is not reached -> SIGNAL_EXIT at the reopen, no short on the same bar
    closes = [BASE + 5 * i for i in range(21)] + [BASE + 5 * 20 - 100] * 9
    log, _ = run(days, closes)
    ent = [e for e in log.events if e[2] == "ENTRY"]
    assert ent[0][1] > days[20].rollover_ms and ent[0][3] == "L"
    ex = next(e for e in log.events if e[2] == "EXIT")
    assert ex[7] == "SIGNAL_EXIT" and days[21].rollover_ms <= ex[1] <= days[21].rollover_ms + 5 * MIN
    assert log.days[21][8:] == ("NO_SIGNAL", "IN_POSITION")
    assert log.days[22][8] == "ENTRY" and next(e for e in log.events if e[2] == "ENTRY" and e[1] > ex[1])[3] == "S"


def test_stop_is_filled_at_the_tick() -> None:
    days = table(date(2016, 5, 2), 30)
    closes = [BASE + 40 * i for i in range(30)]
    crash = days[21].rollover_ms - 5 * 3_600_000
    log, _ = run(days, closes, extra={21: [(crash, BASE - 5000)]})
    sl = [e for e in log.events if e[2] == "EXIT" and e[7] == "SL"]
    assert sl and sl[0][1] == crash and sl[0][4] == BASE - 5000


def test_late_reopen_is_skipped() -> None:
    days = table(date(2016, 5, 2), 30)
    log, _ = run(days, [BASE + 40 * i for i in range(30)], reopen_offset_ms=6 * MIN)
    skips = {e[7] for e in log.events if e[2] == "SKIP"}
    assert "SKIPPED_BLOCKED:late" in skips and not any(e[2] == "ENTRY" for e in log.events)


def test_gold_waits_for_the_end_of_the_daily_break() -> None:
    assert f4.reopen_ms("2016-07-05", w.make_day(date(2016, 7, 5)).rollover_ms, "XAUUSD") == \
        w.make_day(date(2016, 7, 5)).rollover_ms + 62 * MIN
    assert f4.reopen_ms("2016-07-05", 123, "EURUSD") == 124


def test_holiday_week_calendar() -> None:
    assert f4.holiday_week(date(2016, 11, 21), "XAUUSD")  # Thanksgiving Thursday
    assert not f4.holiday_week(date(2016, 11, 21), "EURUSD")
    assert not f4.holiday_week(date(2017, 12, 20), "EURUSD")  # 24 Dec 2017 is a Sunday, 25 Dec the next week
    assert not f4.holiday_week(date(2017, 12, 18), "EURUSD")
    assert f4.holiday_week(date(2018, 12, 24), "EURUSD") is True  # 25 Dec Tuesday after a Monday entry
    assert f4.holiday_week(date(2017, 4, 12), "XAUUSD") and not f4.holiday_week(date(2017, 4, 12), "GBPUSD")  # Good Friday


def test_swap_is_booked_for_every_rollover_held() -> None:
    days = table(date(2016, 5, 2), 30)
    ts, bid, ask = bars(days, [BASE + 40 * i for i in range(30)])
    sc = cs.scenario("BASE", "SWAPCUR", "EURUSD")
    times, weights = cs.rollovers(int(ts[0]), int(ts[-1]))
    log = f4.run(ts, bid, ask, days, spec(), f4.Variant.of(10), costs=cs.Costs(sc, times, weights))
    entry = next(e for e in log.events if e[2] == "ENTRY")
    wd = datetime.fromtimestamp(entry[1] / 1000 - 6 * 3600, tz=UTC).weekday()
    expected = {0: 1 + 3 + 1, 1: 3 + 1, 2: 1}[wd]  # Mon evening: Tue, Wed (x3), Thu rollovers before Friday 20:45
    assert log.costs[0][3] == expected


def test_guards() -> None:
    with pytest.raises(ValueError):
        f4.Variant.of(15)
    days = table(date(2016, 5, 2), 3)
    ts, bid, ask = bars(days, [BASE] * 3)
    with pytest.raises(ValueError):
        f4.run(ts, bid, ask, days, f4.Spec(digits=5, contract_size=1e5, s_med=7), f4.Variant.of(10))


def test_week_exit_never_precedes_the_entry_at_the_end_of_the_table() -> None:
    # the table ends on a Monday: that week's exit (Monday 20:45 UTC) lies before the Monday-evening entry; the
    # position must leave on the first tick after the entry, not on a tick before it (regression)
    days = table(date(2016, 5, 2), 21)  # days[20] = Monday 2016-05-30
    closes = [BASE + 40 * i for i in range(21)]
    log, _ = run(days, closes, extra={20: [(days[20].rollover_ms + 2 * MIN, BASE + 900), (days[20].rollover_ms + 10 * MIN, BASE + 950)]})
    ent = next(e for e in log.events if e[2] == "ENTRY")
    ex = next(e for e in log.events if e[2] == "EXIT")
    assert ex[0] > ent[0] and ex[1] > ent[1]
