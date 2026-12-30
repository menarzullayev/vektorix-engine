"""F2 parity harness (scripts/f2_parity.py): input files, reference log layout, tier-B guard, comparison verdicts.

No MT5 is needed: the EA's output is simulated by copying the reference files (a perfect EA) or by corrupting them.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from datetime import date
from fractions import Fraction
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

from vektorix.backtest import f2_windows as w

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "f2_parity.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("f2_parity_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["f2_parity_script"] = mod
    spec.loader.exec_module(mod)
    return mod


fp = _load()

JOURNAL = (
    "CS\t0\t10:00:00.000\tTester\tF2S_S01_x10,M1: generating based on real ticks\n"
    "CS\t0\t10:00:00.001\tTester\tF2S_S01_x10,M1: real ticks begin from 2016.02.01 00:00:00\n"
    "CS\t0\t10:00:01.000\tTester\tF2S_S01_x10,M1: {ticks} ticks, 12 bars generated. Environment synchronized\n"
)


def make_perfect_ea_output(work: Path, name: str, out: Path, ticks: int | None = None, journal_ticks: int | None = None) -> dict[str, object]:
    """Copy the reference files as an EA that agrees with them in every table, plus its meta file and a good journal."""
    meta: dict[str, object] = json.loads((work / f"{name}.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    for kind in fp.TABLES:
        shutil.copy(work / f"{name}.ref.{kind}.csv", out / f"{name}.{kind}.csv")
    n = meta["ticks"] if ticks is None else ticks
    (out / f"{name}.meta.csv").write_text(
        f"key,value\nticks_seen,{n}\nfirst_msc,1\nlast_msc,2\nend_reached,1\nday_rows,{meta['days']}\nerrors,0\n", encoding="ascii")
    (out / f"{name}.journal.log").write_text(JOURNAL.format(ticks=meta["ticks"] if journal_ticks is None else journal_ticks), encoding="utf-8")
    return meta


@pytest.fixture(scope="module")
def s01(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    work = tmp_path_factory.mktemp("f2parity")
    fp.synthetic(work, "S-01")
    return work, "F2S_S01_BASE_SWAP0"


# ---------------------------------------------------------------- small helpers


def test_months_back_and_k() -> None:
    assert fp.months_back("2016-03", 1) == ["2016-02", "2016-03"]
    assert fp.months_back("2016-01", 1) == ["2015-12", "2016-01"]
    assert [fp.k_code(fp.k_fraction(x)) for x in ("0.5", "1.0", "1.5")] == ["05", "10", "15"]
    assert fp.k_fraction("1.5") == Fraction(3, 2)


@pytest.mark.parametrize("bad", ["0.75", "2", "0", "-1"])
def test_k_outside_the_registered_set_is_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="k must be"):
        fp.k_fraction(bad)


@pytest.mark.parametrize("bad", ["a b", "x/y", "x\\y", "", "x;y"])
def test_case_names_are_restricted(bad: str) -> None:
    with pytest.raises(ValueError, match="bad case name"):
        fp.validate_name(bad)


def test_cell_formats() -> None:
    assert fp.cell(float("nan")) == "nan"
    assert fp.cell(200.0) == "200.000000"
    assert fp.cell(True) == "1" and fp.cell(None) == "" and fp.cell(7) == "7"


def test_policy_lines_count_the_ordinal_inside_one_millisecond() -> None:
    clock = np.array([10, 10, 10, 11, 12, 12], dtype=np.int64)
    blocked = np.array([0, 2, 1, 0, 0, 3], dtype=np.uint8)
    assert fp.policy_lines(blocked, clock) == ["time_msc,ordinal,code", "10,1,2", "10,2,1", "12,1,3"]


def test_tester_range_is_one_day_longer() -> None:
    last = int(np.datetime64("2016-03-31T21:59:00", "ms").astype(np.int64))
    assert fp.tester_date(last + 2 * fp.DAY) == "2016.04.02"
    assert fp.tester_date(last) == "2016.03.31"


# ---------------------------------------------------------------- tier B guard


@pytest.mark.parametrize(("month", "warm"), [("2017-04", 1), ("2018-01", 1), ("2016-01", 1), ("2017-03", 0)])
def test_months_outside_tier_b_are_refused_before_any_file_is_opened(tmp_path: Path, month: str, warm: int) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises((PermissionError, ValueError)):
        fp.prepare(missing, missing / "catalog.json", "EURUSD", month, "1.0", "V2S1", "SWAP0", tmp_path / "out", "P0", warm)
    assert not (tmp_path / "out").exists()


def test_unknown_policy_and_symbol_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="policy"):
        fp.prepare(tmp_path, tmp_path / "c.json", "EURUSD", "2016-03", "1.0", "V2S1", "SWAP0", tmp_path / "o", "P3")
    with pytest.raises(ValueError, match="unknown symbol"):
        fp.prepare(tmp_path, tmp_path / "c.json", "USDJPY", "2016-03", "1.0", "V2S1", "SWAP0", tmp_path / "o")


# ---------------------------------------------------------------- synthetic preparation


def test_synthetic_s01_writes_every_input_file(s01: tuple[Path, str]) -> None:
    work, name = s01
    for suffix in ("windows.csv", "gaps.csv", "rollovers.csv", "ref.days.csv", "ref.events.csv", "ref.costs.csv", "json"):
        assert (work / f"{name}.{suffix}").is_file(), suffix
    assert not (work / f"{name}.policy.csv").exists()
    meta = json.loads((work / f"{name}.json").read_text(encoding="utf-8"))
    inp = meta["ea_inputs"]
    assert (inp["InpKNum"], inp["InpKDen"]) == (1, 1)
    assert inp["InpEndTicks"] == meta["ticks"] == 1452 and inp["InpEndMsc"] == meta["end_msc"]
    assert inp["InpSMed"] == 7 and inp["InpCostMult"] == 15 and inp["InpLateMs"] == 300_000 and inp["InpM20Days"] == 20
    assert inp["InpMinMinutes"] == 50 and inp["InpSpreadMult"] == 1.0, "v0.4 inputs: thin-window minimum, spread multiplier of the view"
    assert inp["InpWindowsFile"] == f"f2\\{name}.windows.csv"
    assert meta["to"] == day_after(meta["end_msc"], 2)
    assert (work / f"{meta['data']}.tk").stat().st_size == 1452 * 24


def day_after(ms: int, days: int) -> str:
    return str(fp.tester_date(ms + days * fp.DAY))


def test_windows_csv_is_the_f2_windows_table(s01: tuple[Path, str]) -> None:
    work, name = s01
    rows = w.read_csv(work / f"{name}.windows.csv")
    assert len(rows) == 22
    dst = {r.day_key: r.dst_offset_min for r in rows}
    assert dst["2016-03-25"] == 0 and dst["2016-03-28"] == 60  # the DST spring pair of scenario S-01


def test_reference_days_agree_with_the_hand_made_expectation(s01: tuple[Path, str]) -> None:
    work, name = s01
    days = fp.read_csv(work / f"{name}.ref.days.csv")
    assert days is not None
    by_key = {r[0]: r for r in days}
    assert by_key["2016-03-25"][10:12] == ["ENTRY", "SIGNAL"] and by_key["2016-03-28"][10:12] == ["ENTRY", "SIGNAL"]
    assert by_key["2016-03-25"][8] == "200.000000"  # M20
    assert fp.read_csv(work / f"{name}.ref.days.csv")[0][8] == "nan"  # warm-up row


def test_s06_gap_records_are_rebuilt_and_checked(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "S-06")
    meta = json.loads((tmp_path / "F2S_S06_BASE_SWAP0.json").read_text(encoding="utf-8"))
    assert meta["blocking_gaps"] == 3  # SOURCE_GAP, HOLIDAY_CANDIDATE, INSTRUMENT_GAP block; DAILY_BREAK and MICRO_GAP do not
    gaps = fp.read_csv(tmp_path / "F2S_S06_BASE_SWAP0.gaps.csv")
    assert gaps is not None and len(gaps) == 3
    days = fp.read_csv(tmp_path / "F2S_S06_BASE_SWAP0.ref.days.csv")
    assert days is not None and [r[11] for r in days[20:]] == ["SKIPPED_BLOCKED:gap"] * 3 + ["SIGNAL"]


def test_unknown_scenario_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown scenario"):
        fp.synthetic(tmp_path, "S-99")


def test_tick_file_is_rewritten_when_the_data_under_the_same_name_changed(tmp_path: Path) -> None:
    ts = np.array([1000, 2000, 3000], dtype=np.int64)
    bid = np.array([110_000, 110_001, 110_002], dtype=np.int64)
    ask = bid + 8
    path = tmp_path / "x.tk"
    assert not fp.tk_is_current(path, ts, bid, ask, 5)
    fp.mt.write_tk(path, ts, bid, ask, 5)
    assert fp.tk_is_current(path, ts, bid, ask, 5)
    assert not fp.tk_is_current(path, ts, bid + 1, ask + 1, 5)
    assert not fp.tk_is_current(path, ts[:2], bid[:2], ask[:2], 5)


def test_build_case_refuses_bad_inputs(tmp_path: Path) -> None:
    sc = fp.cost_model.scenario("BASE", "SWAP0", "EURUSD")
    spec = fp.f2.Spec(digits=5, contract_size=100_000.0, s_med=7)
    ts = np.array([1000, 900], dtype=np.int64)  # goes backwards
    bid = np.array([110_000, 110_000], dtype=np.int64)
    with pytest.raises(ValueError, match="goes backwards"):
        fp.build_case(tmp_path, "c", "d", ts, bid, bid + 8, 5, "EURUSD", [], Fraction(1), spec, 0, [], None, sc, None)
    with pytest.raises(ValueError, match="trade_from"):
        fp.build_case(tmp_path, "c", "d", ts[:1], bid[:1], bid[:1] + 8, 5, "EURUSD", [], Fraction(1), spec, 5, [], None, sc, None)
    with pytest.raises(ValueError, match="policy codes"):
        fp.build_case(tmp_path, "c", "d", ts[:1], bid[:1], bid[:1] + 8, 5, "EURUSD", [], Fraction(1), spec, 0, [], None, sc,
                      np.zeros(3, dtype=np.uint8))


# ---------------------------------------------------------------- comparison


def test_same_compares_numbers_and_text() -> None:
    assert fp.same("200.000000", "200.0") and fp.same("nan", "nan") and fp.same("5", "5")
    assert not fp.same("nan", "1.0") and not fp.same("110208", "110209") and not fp.same("L", "S")
    assert not fp.same("1.5", "abc")


def test_a_perfect_ea_passes_every_table(s01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = s01
    make_perfect_ea_output(work, name, tmp_path / "out")
    res = fp.compare(work, name, tmp_path / "out")
    assert res["verdict"] == "PASS"
    assert [c["verdict"] for c in res["checks"]] == ["PASS"] * 4
    assert res["checks"][1]["rows_equal"] == 4


def test_a_different_price_is_unexplained(s01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = s01
    make_perfect_ea_output(work, name, tmp_path / "out")
    path = tmp_path / "out" / f"{name}.events.csv"
    path.write_text(path.read_text(encoding="ascii").replace("110208", "110209", 1), encoding="ascii")
    res = fp.compare(work, name, tmp_path / "out")
    events = next(c for c in res["checks"] if c["what"] == "events")
    assert events["verdict"] == "UNEXPLAINED" and events["rows_different"] == 1 and events["first_difference"][0] == 0
    assert res["verdict"] == "UNEXPLAINED"


def test_a_missing_or_extra_row_is_unexplained(s01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = s01
    make_perfect_ea_output(work, name, tmp_path / "out")
    days = tmp_path / "out" / f"{name}.days.csv"
    lines = days.read_text(encoding="ascii").splitlines()
    days.write_text("\n".join(lines[:-1]) + "\n", encoding="ascii")  # one day row less
    costs = tmp_path / "out" / f"{name}.costs.csv"
    costs.write_text(costs.read_text(encoding="ascii") + "1,0,0,0,0.000000,0.000000\n", encoding="ascii")  # one cost row more
    res = fp.compare(work, name, tmp_path / "out")
    verdict = {c["what"]: c["verdict"] for c in res["checks"]}
    assert verdict["days"] == "UNEXPLAINED" and verdict["costs"] == "UNEXPLAINED" and verdict["events"] == "PASS"


def test_an_error_event_is_unexplained_even_when_the_rows_match(s01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = s01
    make_perfect_ea_output(work, name, tmp_path / "out")
    path = tmp_path / "out" / f"{name}.events.csv"
    path.write_text(path.read_text(encoding="ascii") + "5,ERROR,-,0,0,0,NO_END_TICK\n", encoding="ascii")
    events = next(c for c in fp.compare(work, name, tmp_path / "out")["checks"] if c["what"] == "events")
    assert events["verdict"] == "UNEXPLAINED" and "ERROR" in events["note"]


def test_a_missing_log_is_blocked_not_passed(s01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = s01
    make_perfect_ea_output(work, name, tmp_path / "out")
    (tmp_path / "out" / f"{name}.costs.csv").unlink()
    res = fp.compare(work, name, tmp_path / "out")
    assert next(c for c in res["checks"] if c["what"] == "costs")["verdict"] == "BLOCKED"
    assert res["verdict"] == "UNEXPLAINED"


def test_a_utf16_log_is_read(s01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = s01
    make_perfect_ea_output(work, name, tmp_path / "out")
    path = tmp_path / "out" / f"{name}.costs.csv"
    path.write_bytes(path.read_text(encoding="ascii").encode("utf-16"))
    assert fp.compare(work, name, tmp_path / "out")["verdict"] == "PASS"


def test_tick_count_and_journal_must_hold(s01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = s01
    make_perfect_ea_output(work, name, tmp_path / "a", ticks=153)
    integ = fp.compare(work, name, tmp_path / "a")["checks"][3]
    assert integ["verdict"] == "UNEXPLAINED" and any("saw 153" in p for p in integ["problems"])
    make_perfect_ea_output(work, name, tmp_path / "b", journal_ticks=150)
    integ = fp.compare(work, name, tmp_path / "b")["checks"][3]
    assert integ["verdict"] == "UNEXPLAINED" and any("delivered 150" in p for p in integ["problems"])
    make_perfect_ea_output(work, name, tmp_path / "c")
    journal = tmp_path / "c" / f"{name}.journal.log"
    journal.write_text(journal.read_text(encoding="utf-8") + "CS\t0\t1\tTester\tF2S_S01_x10,M1: 3 real ticks discarded\n", encoding="utf-8")
    integ = fp.compare(work, name, tmp_path / "c")["checks"][3]
    assert integ["verdict"] == "UNEXPLAINED" and any("discarded" in p for p in integ["problems"])
    make_perfect_ea_output(work, name, tmp_path / "d")
    (tmp_path / "d" / f"{name}.journal.log").unlink()
    assert fp.compare(work, name, tmp_path / "d")["checks"][3]["verdict"] == "UNEXPLAINED"


def test_ea_flags_in_the_meta_file_are_checked(s01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = s01
    make_perfect_ea_output(work, name, tmp_path / "out")
    meta = tmp_path / "out" / f"{name}.meta.csv"
    meta.write_text(meta.read_text(encoding="ascii").replace("end_reached,1", "end_reached,0").replace("errors,0", "errors,2"), encoding="ascii")
    integ = fp.compare(work, name, tmp_path / "out")["checks"][3]
    assert integ["verdict"] == "UNEXPLAINED"
    assert any("last tick" in p for p in integ["problems"]) and any("ERROR" in p for p in integ["problems"])


def test_compare_needs_the_reference(tmp_path: Path) -> None:
    (tmp_path / "x.json").write_text(json.dumps({"ticks": 1, "days": 1, "tester_symbol": "X"}), encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="reference log"):
        fp.compare(tmp_path, "x", tmp_path)


def test_main_exit_code_follows_the_verdict(s01: tuple[Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    work, name = s01
    make_perfect_ea_output(work, name, tmp_path / "ok")
    assert fp.main(["compare", str(work), name, str(tmp_path / "ok")]) == 0
    assert "PASS" in capsys.readouterr().out
    make_perfect_ea_output(work, name, tmp_path / "bad", ticks=1)
    assert fp.main(["compare", str(work), name, str(tmp_path / "bad")]) == 1
    with pytest.raises(SystemExit):
        fp.main(["nonsense"])


# ---------------------------------------------------------------- v0.4: raw bid, rollover column, thin-window input


@pytest.mark.parametrize("mult", [1.0, 1.5, 2.0, 3.0])
def test_unstress_bid_inverts_stress_ticks_on_every_spread(mult: float) -> None:
    """The EA recovers the raw bid from the stressed tick (A-3): exact on all spreads, crossed and locked quotes included."""
    rng = np.random.default_rng(3)
    spread = np.concatenate([np.arange(-12, 400), rng.integers(-5, 3000, 5000)])
    bid = rng.integers(100_000, 130_000, len(spread)).astype(np.int64)
    ask = bid + spread
    sbid, sask = fp.cost_model.stress_ticks(bid, ask, mult)
    assert np.array_equal(fp.unstress_bid(sbid, sask, mult), bid)
    if mult != 1.0:
        assert not np.array_equal(sbid, bid)


def test_unstress_bid_refuses_a_spread_that_stress_ticks_cannot_have_made() -> None:
    bid = np.array([110_000], dtype=np.int64)
    with pytest.raises(ValueError, match="raw spreads"):
        fp.unstress_bid(bid, bid + 1, 1.5)  # floor(1.5 * s + 0.5) is never 1: 0 -> 0, 1 -> 2


def test_build_case_refuses_a_case_whose_raw_bid_the_ea_could_not_recover(tmp_path: Path) -> None:
    sc = fp.cost_model.scenario("V2S1", "SWAP0", "EURUSD")
    spec = fp.f2.Spec(digits=5, contract_size=100_000.0, s_med=7)
    ts = np.array([1000, 2000], dtype=np.int64)
    raw = np.array([110_000, 110_000], dtype=np.int64)
    sbid, sask = fp.cost_model.stress_ticks(raw, raw + 8, 1.5)
    with pytest.raises(ValueError, match="cannot be recovered"):
        fp.build_case(tmp_path, "c", "d", ts, sbid, sask, 5, "EURUSD", [], Fraction(1), spec, 0, [], None, sc, None, raw_bid=raw + 1)
    with pytest.raises(ValueError, match="raw bids"):
        fp.build_case(tmp_path, "c", "d", ts, sbid, sask, 5, "EURUSD", [], Fraction(1), spec, 0, [], None, sc, None, raw_bid=raw[:1])


def test_a_stressed_case_hands_the_ea_the_multiplier_and_logs_the_raw_signal_columns(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "V-05", "V2S1", "SWAP0")
    fp.synthetic(tmp_path, "V-05", "BASE", "SWAP0")
    stressed = json.loads((tmp_path / "F2S_V05_V2S1_SWAP0.json").read_text(encoding="utf-8"))
    plain = json.loads((tmp_path / "F2S_V05_BASE_SWAP0.json").read_text(encoding="utf-8"))
    assert stressed["ea_inputs"]["InpSpreadMult"] == 1.5 and plain["ea_inputs"]["InpSpreadMult"] == 1.0
    assert stressed["ea_inputs"]["InpMinMinutes"] == plain["ea_inputs"]["InpMinMinutes"] == 50
    assert stressed["data"] != plain["data"], "a different custom symbol per stress"
    # the raw columns of the days table (b0, b1, window min / max, m20, r, decision, reason) do not depend on the stress at all
    d_stressed = fp.read_csv(tmp_path / "F2S_V05_V2S1_SWAP0.ref.days.csv")
    d_plain = fp.read_csv(tmp_path / "F2S_V05_BASE_SWAP0.ref.days.csv")
    assert d_stressed == d_plain
    ev_s = fp.read_csv(tmp_path / "F2S_V05_V2S1_SWAP0.ref.events.csv")
    ev_p = fp.read_csv(tmp_path / "F2S_V05_BASE_SWAP0.ref.events.csv")
    assert ev_s is not None and ev_p is not None and [r[1:3] for r in ev_s] == [r[1:3] for r in ev_p]
    assert ev_s[0][3] == "110210" and ev_p[0][3] == "110208", "the execution price is the stressed one"


def test_the_windows_csv_has_the_rollover_column_for_the_ea(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "V-01")
    lines = (tmp_path / "F2S_V01_BASE_SWAP0.windows.csv").read_text(encoding="ascii").split("\n")
    assert lines[0] == "day_key,t0_ms,t1_ms,exit_ms,dst_offset_min,rollover_ms"
    last = lines[-2].split(",")
    assert len(last) == 6 and last[0] == "2016-06-02" and int(last[5]) == w.make_day(date.fromisoformat("2016-06-02")).rollover_ms


def test_new_scenarios_write_the_gap_records_the_ea_reads(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "V-03")
    meta = json.loads((tmp_path / "F2S_V03_BASE_SWAP0.json").read_text(encoding="utf-8"))
    assert meta["blocking_gaps"] == 4
    days = fp.read_csv(tmp_path / "F2S_V03_BASE_SWAP0.ref.days.csv")
    assert days is not None and [r[11] for r in days[20:]] == ["SIGNAL", "SKIPPED_BLOCKED:gap", "SIGNAL", "SKIPPED_BLOCKED:gap"]
