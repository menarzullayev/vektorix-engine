"""Gaps catalogue v3 (D-104): SOURCE_TRUNCATION rule, positive and negative cases."""

from datetime import UTC, date, datetime

from vektorix.backtest import data_policy as dp
from vektorix.backtest import f2_windows as w
from vektorix.backtest import gap_truncation as gt

UNTIL = int(datetime(2022, 1, 1, tzinfo=UTC).timestamp()) * 1000


def ms(y: int, mo: int, d: int, h: int, mi: int = 0, s: int = 0) -> int:
    return int(datetime(y, mo, d, h, mi, s, tzinfo=UTC).timestamp()) * 1000


def rec(sym: str, kind: str, a: int, b: int) -> dict:
    return {"symbol": sym, "kind": kind, "start_ms": a, "end_ms": b}


SPANS = {s: [ms(2016, 1, 1, 0), ms(2023, 1, 1, 0)] for s in ("EURUSD", "GBPUSD", "XAUUSD")}


def run(gaps: list[dict]) -> tuple[dict, dict]:
    return gt.reclassify({"catalog_version": 2, "gaps": gaps, "spans": SPANS}, UNTIL, w.scheduled_close_ms)


def test_summer_friday_cut_with_others_trading_is_a_truncation() -> None:
    # 2016-07-01 (EDT): EURUSD stops 19:05, close 20:59; GBPUSD and XAUUSD trade until their weekend gap at ~21:00
    g = [rec("EURUSD", "WEEKEND", ms(2016, 7, 1, 19, 5, 13), ms(2016, 7, 3, 21, 1)),
         rec("GBPUSD", "WEEKEND", ms(2016, 7, 1, 20, 59, 55), ms(2016, 7, 3, 21, 1)),
         rec("XAUUSD", "WEEKEND", ms(2016, 7, 1, 20, 59), ms(2016, 7, 3, 22, 5))]
    v3, audit = run(g)
    assert [x["kind"] for x in v3["gaps"]] == ["SOURCE_TRUNCATION", "WEEKEND", "WEEKEND"]
    assert audit["renamed"][0]["trading_elsewhere"] == ["GBPUSD", "XAUUSD"] and not audit["early_friday_all_symbols"]
    assert v3["catalog_version"] == 3 and v3["by_kind"] == {"SOURCE_TRUNCATION": 1, "WEEKEND": 2}


def test_winter_friday_all_symbols_early_is_not_a_truncation() -> None:
    # 2016-01-22 (EST): close 21:59 / 21:58, but all three stop at ~21:00-21:05 -> schedule evidence, stays WEEKEND
    g = [rec("EURUSD", "WEEKEND", ms(2016, 1, 8, 21, 5, 20), ms(2016, 1, 10, 22, 1)),
         rec("GBPUSD", "WEEKEND", ms(2016, 1, 8, 21, 5, 27), ms(2016, 1, 10, 22, 1)),
         rec("XAUUSD", "WEEKEND", ms(2016, 1, 8, 20, 59, 59), ms(2016, 1, 10, 23, 0))]
    v3, audit = run(g)
    assert [x["kind"] for x in v3["gaps"]] == ["WEEKEND"] * 3
    assert len(audit["early_friday_all_symbols"]) == 3 and not audit["renamed"]


def test_stop_within_thirty_minutes_of_close_is_normal() -> None:
    g = [rec("EURUSD", "WEEKEND", ms(2016, 7, 1, 20, 30), ms(2016, 7, 3, 21, 1))]  # 29 min before 20:59
    assert run(g)[0]["gaps"][0]["kind"] == "WEEKEND"
    g = [rec("EURUSD", "WEEKEND", ms(2016, 7, 1, 20, 29), ms(2016, 7, 3, 21, 1))]  # exactly 30 min: not more than 30
    assert run(g)[0]["gaps"][0]["kind"] == "WEEKEND"


def test_gold_holiday_early_close_is_scheduled() -> None:
    # Friday after Thanksgiving 2016: gold closes 12:00 New York = 17:00 UTC; a stop at 18:44 is after it
    g = [rec("XAUUSD", "WEEKEND", ms(2016, 11, 25, 18, 44), ms(2016, 11, 27, 23, 0))]
    assert run(g)[0]["gaps"][0]["kind"] == "WEEKEND"


def test_other_symbol_in_its_own_gap_does_not_count_as_trading() -> None:
    g = [rec("EURUSD", "WEEKEND", ms(2016, 7, 1, 19, 5), ms(2016, 7, 3, 21, 1)),
         rec("GBPUSD", "SOURCE_GAP", ms(2016, 7, 1, 18, 0), ms(2016, 7, 1, 23, 0))]
    v3, audit = run(g)
    assert v3["gaps"][0]["kind"] == "WEEKEND" and len(audit["early_friday_all_symbols"]) == 1


def test_non_friday_and_non_weekend_records_are_untouched() -> None:
    g = [rec("EURUSD", "WEEKEND", ms(2016, 6, 30, 19, 0), ms(2016, 7, 3, 21, 1)),  # Thursday start
         rec("EURUSD", "SOURCE_GAP", ms(2016, 7, 8, 19, 0), ms(2016, 7, 10, 21, 1))]  # Friday but not WEEKEND
    assert [x["kind"] for x in run(g)[0]["gaps"]] == ["WEEKEND", "SOURCE_GAP"]


def test_records_after_the_oos_boundary_are_copied_unexamined() -> None:
    g = [rec("EURUSD", "WEEKEND", ms(2022, 7, 1, 19, 5), ms(2022, 7, 3, 21, 1))]
    v3, audit = run(g)
    assert v3["gaps"] == g and audit["records_examined"] == 0


def test_input_is_not_modified_and_bounds_are_kept() -> None:
    g = [rec("EURUSD", "WEEKEND", ms(2016, 7, 1, 19, 5), ms(2016, 7, 3, 21, 1))]
    cat = {"catalog_version": 2, "gaps": g, "spans": SPANS}
    v3, _ = gt.reclassify(cat, UNTIL, w.scheduled_close_ms)
    assert g[0]["kind"] == "WEEKEND" and v3["gaps"][0]["start_ms"] == g[0]["start_ms"]


def test_data_policy_blocks_truncation_like_a_source_gap() -> None:
    assert "SOURCE_TRUNCATION" in dp.BLOCKING_GAP_KINDS and "SOURCE_TRUNCATION" in dp.P3_GAP_KINDS
    a, b = ms(2016, 7, 1, 19, 5), ms(2016, 7, 3, 21, 1)
    idx = dp.GapIndex.from_catalog({"gaps": [rec("EURUSD", "SOURCE_TRUNCATION", a, b)]}, "EURUSD")
    assert idx.in_gap(a, b) and not dp.GapIndex.from_catalog({"gaps": [rec("EURUSD", "WEEKEND", a, b)]}, "EURUSD").in_gap(a, b)


def test_tier_b_forensic_fridays_match_the_schedule_used() -> None:
    assert w.scheduled_close_ms(date(2016, 7, 1), "EURUSD") == ms(2016, 7, 1, 20, 59)
    assert w.scheduled_close_ms(date(2016, 3, 18), "XAUUSD") == ms(2016, 3, 18, 20, 58)


def test_v31_good_friday_gold_is_scheduled_not_a_truncation() -> None:
    g = [rec("XAUUSD", "WEEKEND", ms(2017, 4, 14, 9, 26, 13), ms(2017, 4, 16, 22, 0))]
    v3, audit = run(g)
    assert v3["gaps"][0]["kind"] == "WEEKEND" and not audit["renamed"] and not audit["early_friday_all_symbols"]


def test_v31_year_end_forex_close_is_scheduled() -> None:
    g = [rec("EURUSD", "WEEKEND", ms(2021, 12, 24, 19, 58), ms(2021, 12, 26, 22, 0)),
         rec("GBPUSD", "WEEKEND", ms(2021, 12, 24, 19, 58, 58), ms(2021, 12, 26, 22, 0))]
    v3, audit = run(g)
    assert [x["kind"] for x in v3["gaps"]] == ["WEEKEND"] * 2 and not audit["early_friday_all_symbols"]


def test_v31_manual_override_2018_10_26_is_a_source_gap_with_evidence() -> None:
    g = [rec(s, "WEEKEND", ms(2018, 10, 26, 18, 35), ms(2018, 10, 28, 21, 0)) for s in ("EURUSD", "GBPUSD", "XAUUSD")]
    v3, audit = run(g)
    assert [x["kind"] for x in v3["gaps"]] == ["SOURCE_GAP"] * 3
    assert len(audit["manual_overrides"]) == 3 and all("census" in r["evidence"] for r in audit["manual_overrides"])
    assert v3["catalog_minor"] == 1
    other = [rec("EURUSD", "WEEKEND", ms(2018, 10, 19, 18, 35), ms(2018, 10, 21, 21, 0))]
    assert not run(other)[1]["manual_overrides"], "the override names one Friday only"
