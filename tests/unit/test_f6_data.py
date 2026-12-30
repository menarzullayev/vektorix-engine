"""F6 H4 bar builder: NY-close grid, DST weeks, weekend, boundary tick, equivalence with the reference ``time_bars``."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from vektorix.backtest import f6_data as fd
from vektorix.backtest.tick_bars import ny_close_server_ms, time_bars

NY = ZoneInfo("America/New_York")


def week_ticks(sunday_17_ny: datetime, step_min: int = 10, hours: int = 120):
    t0 = int(sunday_17_ny.astimezone(UTC).timestamp() * 1000)
    ts = t0 + np.arange(0, hours * 60, step_min, dtype=np.int64) * 60_000
    rng = np.random.default_rng(3)
    bid = 100_000 + np.cumsum(rng.integers(-5, 6, len(ts))).astype(np.int64)
    return ts, bid


def utc(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, UTC)


def test_bar_opens_are_ny_17_21_01_05_09_13_in_winter_and_summer() -> None:
    for sunday in (datetime(2017, 1, 8, 17, tzinfo=NY), datetime(2017, 7, 9, 17, tzinfo=NY)):
        ts, bid = week_ticks(sunday)
        ts = np.append(
            ts, ts[-1] + 3 * 3_600_000
        )  # a tick after the close: the last bar of the week is complete
        b = fd.h4_bars(ts, bid_i=np.append(bid, bid[-1]))
        assert len(b["open_ms"]) >= 29
        ny = [utc(int(m)).astimezone(NY) for m in b["open_ms"]]
        assert [x.hour for x in ny[:6]] == [17, 21, 1, 5, 9, 13] and ny[0].weekday() == 6
        assert all(x.hour in fd.GRID_HOURS_NY and x.minute == 0 for x in ny)
        assert set(np.diff(b["open_ms"]).tolist()) <= {fd.H4_MS}


def test_dst_week_keeps_the_ny_grid_and_utc_opens_shift_by_one_hour() -> None:
    w_est = week_ticks(
        datetime(2017, 3, 5, 17, tzinfo=NY)
    )  # Sunday before the US DST change (Mar 12 2017)
    w_edt = week_ticks(
        datetime(2017, 3, 12, 17, tzinfo=NY)
    )  # Sunday of the change: opens at 17:00 EDT = 21:00 UTC
    a, b = fd.h4_bars(*w_est), fd.h4_bars(*w_edt)
    assert utc(int(a["open_ms"][0])).hour == 22 and utc(int(b["open_ms"][0])).hour == 21
    assert utc(int(b["open_ms"][0])).astimezone(NY).hour == 17


def test_weekend_produces_no_bar_and_cuts_the_grid() -> None:
    t1, p1 = week_ticks(datetime(2017, 1, 8, 17, tzinfo=NY))
    t2, p2 = week_ticks(datetime(2017, 1, 15, 17, tzinfo=NY))
    b = fd.h4_bars(np.concatenate([t1, t2]), np.concatenate([p1, p2]))
    d = np.diff(b["open_ms"])
    assert (d > 2 * fd.H4_MS).sum() == 1 and d.max() > 48 * 3_600_000
    a = fd.bar_audit(b["open_ms"])
    assert a["off_grid"] == 0 and a["increasing"] and a["gaps_over_8h"] == 1


def test_a_tick_on_the_boundary_opens_the_new_bar_and_last_bar_is_dropped() -> None:
    t0 = int(datetime(2017, 1, 8, 17, tzinfo=NY).astimezone(UTC).timestamp() * 1000)
    ts = np.array([t0, t0 + 1000, t0 + fd.H4_MS, t0 + fd.H4_MS + 5000], dtype=np.int64)
    b = fd.h4_bars(ts, np.array([10, 30, 20, 25], dtype=np.int64))
    assert b["open_ms"].tolist() == [t0] and (
        b["open"][0],
        b["high"][0],
        b["low"][0],
        b["close"][0],
    ) == (10, 30, 10, 30)


def test_matches_the_reference_time_bars() -> None:
    ts, bid = week_ticks(datetime(2017, 3, 12, 17, tzinfo=NY), step_min=3)
    ours = fd.h4_bars(ts, bid)
    srv = [(ny_close_server_ms(int(t)), int(p), int(p)) for t, p in zip(ts, bid, strict=True)]
    ref = time_bars(srv, fd.H4_MS)[:-1]
    assert len(ref) == len(ours["open_ms"])
    for r, i in zip(ref, range(len(ref)), strict=True):
        assert (r.open, r.high, r.low, r.close) == (
            ours["open"][i],
            ours["high"][i],
            ours["low"][i],
            ours["close"][i],
        )


def test_window_guard_is_checked_before_any_file_is_read() -> None:
    with pytest.raises(PermissionError):
        fd.check_months("2016-09", "2017-01")
    with pytest.raises(PermissionError):
        fd.check_months("2026-01", "2026-11")
    with pytest.raises(ValueError):
        fd.check_months("2017-13", "2017-14")
    assert fd.check_months("2016-10", "2016-12") == ["2016-10", "2016-11", "2016-12"]


def _ticks_at(utc_list: list[tuple[datetime, int]]):
    ts = np.array([int(t.timestamp() * 1000) for t, _ in utc_list], dtype=np.int64)
    return ts, np.array([p for _, p in utc_list], dtype=np.int64)


def _week_with_edges():
    u = lambda *a: datetime(*a, tzinfo=UTC)  # noqa: E731
    rows = [
        (u(2016, 11, 5, 15, 0), 90)
    ]  # New York Saturday 10:00 (server Saturday): closed market -> dropped
    rows += [
        (u(2016, 11, 6, 15, 0), 95)
    ]  # New York Sunday 10:00 (server Sunday, not the 16:xx hour): closed -> dropped
    rows += [
        (u(2016, 11, 6, 21, 1), 100),
        (u(2016, 11, 6, 21, 30), 140),
    ]  # Sunday EARLY open 16:01 and 16:30 New York: kept
    rows += [
        (u(2016, 11, 6, 22, 0) + timedelta(minutes=10 * k), 110 + k) for k in range(720)
    ]  # the regular week from 17:00 NY
    rows += [
        (u(2016, 11, 11, 22, 5), 300),
        (u(2016, 11, 11, 22, 20), 310),
    ]  # after the 17:00 NY close of Friday (server Saturday): dropped
    rows += [
        (u(2016, 11, 13, 22, 0), 500),
        (u(2016, 11, 13, 23, 0), 510),
        (u(2016, 11, 14, 5, 0), 520),
    ]  # next week
    return _ticks_at(sorted(rows))


def test_clean_ticks_keeps_the_early_sunday_hour_and_drops_the_closed_market() -> None:
    ts, _ = _week_with_edges()
    keep, rep = fd.clean_ticks(ts)
    assert rep == {"saturday": 3, "sunday_early_kept": 2, "sunday_other": 1}
    assert int((~keep).sum()) == 4
    assert (
        not keep[0] and not keep[1] and keep[2] and keep[3]
    )  # closed-market quotes gone, the two Sunday 16:xx quotes stay


def test_early_sunday_ticks_join_the_first_monday_bar_and_no_weekend_bar_exists() -> None:
    ts, bid = _week_with_edges()
    keep, _ = fd.clean_ticks(ts)
    b = fd.h4_bars(ts[keep], bid[keep])
    ny = [utc(int(m)).astimezone(NY) for m in b["open_ms"]]
    assert all(x.weekday() != 5 and not (x.weekday() == 6 and x.hour < 17) for x in ny)
    assert utc(int(b["open_ms"][0])) == datetime(
        2016, 11, 6, 22, 0, tzinfo=UTC
    )  # the first bar keeps its nominal open (17:00 NY)
    assert (
        b["open"][0] == 100 and b["ticks"][0] >= 2 + 24
    )  # the early quotes are in it, its open is the first quote
    week1_last = int(
        np.flatnonzero(b["open_ms"] < int(datetime(2016, 11, 12, tzinfo=UTC).timestamp() * 1000))[
            -1
        ]
    )
    assert (
        b["high"][week1_last] == 110 + 719
    )  # the closed Friday bar is untouched by the dropped late quotes (300, 310)
    assert (
        int(b["ticks"].sum()) <= int(keep.sum()) and int(keep.sum()) - int(b["ticks"].sum()) <= 3
    )  # only the final bar is left out
