"""Tests for gap classification (offline, hand-built timestamps)."""

from __future__ import annotations

from datetime import UTC, datetime

from vektorix.adapters.market_data import exness_calendar as cal


def ms(s: str) -> int:
    return int(datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp() * 1000)


def test_weekend_gap_by_any_friday_start_hour() -> None:
    assert cal.classify_gap("EURUSD", ms("2016-01-08T21:59:39"), ms("2016-01-10T21:02:03")) == cal.WEEKEND
    assert cal.classify_gap("XAUUSD", ms("2016-01-29T19:05:40"), ms("2016-01-31T23:00:01")) == cal.WEEKEND


def test_gold_daily_break_only_for_gold() -> None:
    a, b = ms("2024-01-02T21:57:58"), ms("2024-01-02T23:01:11")
    assert cal.classify_gap("XAUUSD", a, b) == cal.DAILY_BREAK
    assert cal.classify_gap("EURUSD", a, b) == ""  # a 63-min hole in FX is NOT a scheduled break


def test_micro_gap_and_holiday_candidate() -> None:
    assert cal.classify_gap("GBPUSD", ms("2021-06-02T10:00:00"), ms("2021-06-02T10:12:00")) == cal.MICRO_GAP
    assert cal.classify_gap("XAUUSD", ms("2024-01-15T19:14:57"), ms("2024-01-15T23:01:03")) == cal.HOLIDAY_CANDIDATE  # Monday
    assert cal.classify_gap("XAUUSD", ms("2024-01-17T19:14:57"), ms("2024-01-17T23:01:03")) == ""  # Wednesday, no holiday


def test_midweek_hole_is_unexplained_until_instruments_agree() -> None:
    eur = cal.Gap("EURUSD", ms("2016-01-22T21:05:20"), ms("2016-01-27T11:12:14"))
    xau = cal.Gap("XAUUSD", ms("2016-01-22T20:59:59"), ms("2016-01-27T11:16:09"))
    kinds = {g.symbol: g.kind for g in cal.classify_all([eur, xau])}
    assert kinds == {"EURUSD": cal.SOURCE_GAP, "XAUUSD": cal.SOURCE_GAP}
    alone = cal.classify_all([eur])
    assert alone[0].kind == cal.INSTRUMENT_GAP


def test_non_overlapping_unexplained_gaps_are_instrument_gaps() -> None:
    a = cal.Gap("EURUSD", ms("2021-03-02T10:00:00"), ms("2021-03-02T13:00:00"))
    b = cal.Gap("GBPUSD", ms("2021-03-09T10:00:00"), ms("2021-03-09T13:00:00"))
    assert {g.kind for g in cal.classify_all([a, b])} == {cal.INSTRUMENT_GAP}


def test_gap_helpers() -> None:
    g = cal.Gap("EURUSD", 0, 2 * cal.MS_H)
    assert g.hours == 2.0 and g.minutes == 120.0


def test_easter_and_good_friday() -> None:
    from datetime import date

    assert cal.easter_sunday(2024) == date(2024, 3, 31)
    assert cal.easter_sunday(2019) == date(2019, 4, 21)
    assert cal.easter_sunday(2023) == date(2023, 4, 9)
    assert date(2024, 3, 29) in cal.closure_days(2024) and date(2024, 12, 25) in cal.closure_days(2024)


def test_holiday_closures_are_not_source_gaps() -> None:
    xmas = [cal.Gap(s, ms("2017-12-22T21:58:58"), ms("2017-12-26T06:00:00")) for s in ("EURUSD", "GBPUSD", "XAUUSD")]
    assert {g.kind for g in cal.classify_all(xmas)} == {cal.HOLIDAY_CLOSURE}
    good_friday = cal.Gap("XAUUSD", ms("2024-03-28T20:56:59"), ms("2024-03-31T22:05:00"))
    assert cal.classify_gap("XAUUSD", good_friday.start_ms, good_friday.end_ms) == cal.HOLIDAY_CLOSURE


def test_long_gap_over_a_holiday_stays_unexplained() -> None:
    long_hole = cal.Gap("EURUSD", ms("2017-12-20T10:00:00"), ms("2017-12-27T10:00:00"))  # 168 h: more than any closure
    assert cal.classify_gap("EURUSD", long_hole.start_ms, long_hole.end_ms) == ""


def test_the_2016_january_outage_is_still_a_source_gap() -> None:
    gaps = [cal.Gap(s, ms("2016-01-22T21:05:20"), ms("2016-01-27T11:12:14")) for s in ("EURUSD", "GBPUSD", "XAUUSD")]
    assert {g.kind for g in cal.classify_all(gaps)} == {cal.SOURCE_GAP}


def test_us_holiday_dates() -> None:
    from datetime import date

    assert date(2018, 5, 28) in cal.us_holidays(2018)  # Memorial Day (last Monday of May)
    assert date(2024, 11, 28) in cal.us_holidays(2024)  # Thanksgiving (4th Thursday)
    assert date(2019, 9, 2) in cal.us_holidays(2019)  # Labor Day
    assert date(2017, 1, 16) in cal.us_holidays(2017)  # MLK (3rd Monday)
    assert date(2024, 6, 19) in cal.us_holidays(2024) and date(2020, 6, 19) not in cal.us_holidays(2020)


def test_gold_us_holiday_short_session_is_candidate_only_for_gold_on_holiday_dates() -> None:
    a, b = ms("2018-05-28T17:00:00"), ms("2018-05-28T22:01:00")  # 5 h, Memorial Day
    assert cal.classify_gap("XAUUSD", a, b) == cal.HOLIDAY_CANDIDATE
    assert cal.classify_gap("EURUSD", a, b) == ""  # FX did not pause
    other = cal.classify_gap("XAUUSD", ms("2018-05-29T17:00:00"), ms("2018-05-29T22:01:00"))  # the next day: no holiday
    assert other == ""
