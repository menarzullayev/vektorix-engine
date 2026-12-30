"""F4 parity harness (scripts/f4_parity.py): input files, extended day table, reference log layout, tier-B guard, comparison.

No MT5 is needed: the EA's output is simulated by copying the reference files (a perfect EA) or by corrupting them.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from datetime import date
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

from vektorix.backtest import f2_windows as w
from vektorix.backtest import f4_reference as f4

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "f4_parity.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("f4_parity_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["f4_parity_script"] = mod
    spec.loader.exec_module(mod)
    return mod


fp = _load()

JOURNAL = (
    "CS\t0\t10:00:00.000\tTester\tF4S_H01_x10,M1: generating based on real ticks\n"
    "CS\t0\t10:00:00.001\tTester\tF4S_H01_x10,M1: real ticks begin from 2016.05.01 00:00:00\n"
    "CS\t0\t10:00:01.000\tTester\tF4S_H01_x10,M1: {ticks} ticks, 12 bars generated. Environment synchronized\n"
)


def make_perfect_ea_output(work: Path, name: str, out: Path, ticks: int | None = None) -> dict[str, object]:
    meta: dict[str, object] = json.loads((work / f"{name}.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    for kind in fp.TABLES:
        shutil.copy(work / f"{name}.ref.{kind}.csv", out / f"{name}.{kind}.csv")
    n = meta["ticks"] if ticks is None else ticks
    (out / f"{name}.meta.csv").write_text(
        f"key,value\nticks_seen,{n}\nfirst_msc,1\nlast_msc,2\nend_reached,1\nday_rows,{meta['days']}\nerrors,0\n", encoding="ascii")
    (out / f"{name}.journal.log").write_text(JOURNAL.format(ticks=meta["ticks"]), encoding="utf-8")
    return meta


@pytest.fixture(scope="module")
def h01(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    work = tmp_path_factory.mktemp("f4parity")
    fp.synthetic(work, "H-01")
    return work, "F4S_H01_BASE_SWAP0"


def test_n_values() -> None:
    assert [fp.n_value(x) for x in ("10", "20", "60")] == [10, 20, 60]


@pytest.mark.parametrize("bad", ["5", "15", "100", "", "10.0", "-10"])
def test_n_outside_the_registered_set_is_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="N must be"):
        fp.n_value(bad)


@pytest.mark.parametrize("bad", ["a b", "x/y", "x\\y", "", "x;y"])
def test_case_names_are_restricted(bad: str) -> None:
    with pytest.raises(ValueError, match="bad case name"):
        fp.validate_name(bad)


@pytest.mark.parametrize(("month", "warm"), [("2017-04", 1), ("2018-01", 1), ("2016-03", 3), ("2016-01", 1), ("2015-12", 1)])
def test_months_outside_tier_b_are_refused_before_any_file_is_opened(tmp_path: Path, month: str, warm: int) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(PermissionError):
        fp.prepare(missing, missing / "catalog.json", "EURUSD", month, "60", "V2S1", "SWAP0", tmp_path / "out", "P0", warm)
    assert not (tmp_path / "out").exists()


def test_the_last_tier_b_month_passes_the_guard(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(FileNotFoundError):  # the guard let it through: the first thing missing is the data itself
        fp.prepare(missing, missing / "catalog.json", "EURUSD", "2017-03", "10", "V2S1", "SWAP0", tmp_path / "out", "P0", 3)


def test_unknown_policy_symbol_n_and_warmup_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="policy"):
        fp.prepare(tmp_path, tmp_path / "c.json", "EURUSD", "2016-06", "10", "V2S1", "SWAP0", tmp_path / "o", "P3")
    with pytest.raises(ValueError, match="unknown symbol"):
        fp.prepare(tmp_path, tmp_path / "c.json", "USDJPY", "2016-06", "10", "V2S1", "SWAP0", tmp_path / "o")
    with pytest.raises(ValueError, match="N must be"):
        fp.prepare(tmp_path, tmp_path / "c.json", "EURUSD", "2016-06", "30", "V2S1", "SWAP0", tmp_path / "o")
    with pytest.raises(ValueError, match="warm-up"):
        fp.prepare(tmp_path, tmp_path / "c.json", "EURUSD", "2016-06", "10", "V2S1", "SWAP0", tmp_path / "o", "P0", 0)


def test_synthetic_writes_every_input_file(h01: tuple[Path, str]) -> None:
    work, name = h01
    for suffix in ("windows.csv", "gaps.csv", "rollovers.csv", "ref.days.csv", "ref.events.csv", "ref.costs.csv", "json"):
        assert (work / f"{name}.{suffix}").is_file(), suffix
    meta = json.loads((work / f"{name}.json").read_text(encoding="utf-8"))
    inp = meta["ea_inputs"]
    assert meta["ea"] == "F4_Parity" and meta["n"] == 10 and inp["InpN"] == 10 and "InpMinMinutes" not in inp
    assert inp["InpEndTicks"] == meta["ticks"] == 150 and inp["InpWindowsFile"] == f"f4\\{name}.windows.csv"
    assert inp["InpSMed"] == 7 and inp["InpLateMs"] == 300_000 and inp["InpSpreadMult"] == 1.0
    assert (work / f"{meta['data']}.tk").stat().st_size == 150 * 24


def test_the_windows_file_carries_what_the_ea_does_not_compute(h01: tuple[Path, str]) -> None:
    work, name = h01
    lines = (work / f"{name}.windows.csv").read_text(encoding="ascii").strip().split("\n")
    assert lines[0] == ",".join(fp.WINDOW_HEADER) and len(lines) == 31
    rows = [r.split(",") for r in lines[1:]]
    assert all(len(r) == 10 for r in rows)
    by_key = {r[0]: r for r in rows}
    monday, friday = by_key["2016-05-02"], by_key["2016-05-06"]
    assert int(monday[6]) == int(monday[5]) + 1, "forex reopens 1 ms after the close"
    assert monday[7] == friday[3], "the weekly exit of a Monday is the Friday exit"
    assert monday[9] == "1" and by_key["2016-05-05"][9] == "0" and by_key["2016-05-04"][9] == "1"  # Mon..Wed are entry days
    assert all(r[8] == "0" for r in rows)


def test_gold_and_holiday_columns_come_from_the_reference(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "H-07")
    rows = [r.split(",") for r in (tmp_path / "F4S_H07_BASE_SWAP0.windows.csv").read_text(encoding="ascii").strip().split("\n")[1:]]
    assert int(rows[0][6]) - int(rows[0][5]) == 62 * 60_000, "gold waits for 18:02 New York"
    fp.synthetic(tmp_path, "H-06")
    rows = [r.split(",") for r in (tmp_path / "F4S_H06_BASE_SWAP0.windows.csv").read_text(encoding="ascii").strip().split("\n")[1:]]
    by_key = {r[0]: r for r in rows}
    assert by_key["2018-12-24"][8] == "1" and by_key["2018-12-18"][8] == "0"
    assert f4.holiday_week(date(2018, 12, 24), "EURUSD")


def test_reference_days_agree_with_the_hand_made_expectation(h01: tuple[Path, str]) -> None:
    work, name = h01
    days = fp.read_csv(work / f"{name}.ref.days.csv")
    assert days is not None and len(days) == 30
    assert all(r[9] == "WARMUP_BARS" for r in days[:20]) and days[0][6] == "-1"
    assert days[20][8:] == ["ENTRY", "SIGNAL"] and days[20][6] == str(100 * f4.FP) and days[21][8:] == ["NO_SIGNAL", "IN_POSITION"]
    assert days[24][8:] == ["NO_SIGNAL", "NOT_ENTRY_DAY"]


def test_fixed_point_atr_and_stop_distance_in_the_written_reference(h01: tuple[Path, str]) -> None:
    work, name = h01
    events = fp.read_csv(work / f"{name}.ref.events.csv")
    assert events is not None
    entry = next(r for r in events if r[1] == "ENTRY")
    assert abs(int(entry[3]) - int(entry[4])) == 200  # D = (2 * 100e6 + 500000) // 1e6 = 200


@pytest.mark.parametrize(("scen", "label"), [("H-02", "SIGNAL_EXIT"), ("H-03", "SL"), ("H-08", "DATA_DEFECT"), ("H-17", "DATA_DEFECT"),
                                              ("H-11", "END_OF_TEST"), ("H-12", "END_OF_TEST"), ("H-18", "TIME_EXIT")])
def test_every_exit_reason_is_written(tmp_path: Path, scen: str, label: str) -> None:
    fp.synthetic(tmp_path, scen)
    name = f"F4S_{scen.replace('-', '')}_BASE_SWAP0"
    events = fp.read_csv(tmp_path / f"{name}.ref.events.csv")
    assert events is not None and label in {r[6] for r in events if r[1] == "EXIT"}


@pytest.mark.parametrize(("scen", "label"), [("H-04", "SKIPPED_BLOCKED:late"), ("H-05", "SKIPPED_BLOCKED:gap"), ("H-06", "SKIPPED_HOLIDAY_WEEK"),
                                              ("H-09", "LAST_TICK"), ("H-10", "LAST_TICK"), ("H-14", "SKIPPED_COST"),
                                              ("H-14-BIG", "SKIPPED_SIZE"), ("H-15", "SKIPPED_BLOCKED:P2"), ("H-16", "WARMUP_DATA")])
def test_every_skip_reason_is_written(tmp_path: Path, scen: str, label: str) -> None:
    fp.synthetic(tmp_path, scen)
    name = f"F4S_{scen.replace('-', '')}_BASE_SWAP0"
    events = fp.read_csv(tmp_path / f"{name}.ref.events.csv")
    assert events is not None and label in {r[6] for r in events if r[1] == "SKIP"}


def test_no_bar_r_zero_and_policy_file(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "H-13")
    days = fp.read_csv(tmp_path / "F4S_H13_BASE_SWAP0.ref.days.csv")
    assert days is not None and days[5][1] == "0" and days[5][9] == "NO_BAR" and "R_ZERO" in {r[9] for r in days}
    fp.synthetic(tmp_path, "H-15")
    name = "F4S_H15_BASE_SWAP0"
    meta = json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8"))
    assert meta["policy_refused_ticks"] == 2 and meta["ea_inputs"]["InpPolicyFile"] == f"f4\\{name}.policy.csv"
    fp.synthetic(tmp_path, "H-01")  # a case without a policy removes a stale policy file of the same name
    assert not (tmp_path / "F4S_H01_BASE_SWAP0.policy.csv").exists()


def test_swap_weight_is_written_for_every_rollover_held(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "H-01", "SS06B", "SWAPCUR")
    costs = fp.read_csv(tmp_path / "F4S_H01_SS06B_SWAPCUR.ref.costs.csv")
    assert costs is not None and len(costs) == 2 and int(costs[0][3]) == 1 + 3 + 1  # Mon evening: Tue, Wed (x3), Thu


def test_random_walk_names_and_variants(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "rw3n20", "V2S1", "SWAP0")
    meta = json.loads((tmp_path / "F4S_rw3n20_V2S1_SWAP0.json").read_text(encoding="utf-8"))
    assert meta["n"] == 20 and meta["days"] == 90 and meta["ref_events"] > 10
    fp.synthetic(tmp_path, "rwx1")
    assert json.loads((tmp_path / "F4S_rwx1_BASE_SWAP0.json").read_text(encoding="utf-8"))["symbol"] == "XAUUSD"


def test_unknown_scenario_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown scenario"):
        fp.synthetic(tmp_path, "H-99")
    with pytest.raises(ValueError, match="unknown scenario"):
        fp.synthetic(tmp_path, "rw3n30")


def test_build_case_refuses_bad_inputs(tmp_path: Path) -> None:
    sc = fp.cost_model.scenario("BASE", "SWAP0", "EURUSD")
    spec = fp.f4.make_spec(5, 100_000.0, 7, "EURUSD")
    ts = np.array([1000, 900], dtype=np.int64)
    bid = np.array([110_000, 110_000], dtype=np.int64)
    with pytest.raises(ValueError, match="goes backwards"):
        fp.build_case(tmp_path, "c", "d", ts, bid, bid + 8, 5, "EURUSD", [], 10, spec, 0, [], None, sc, None)
    with pytest.raises(ValueError, match="trade_from"):
        fp.build_case(tmp_path, "c", "d", ts[:1], bid[:1], bid[:1] + 8, 5, "EURUSD", [], 10, spec, 5, [], None, sc, None)
    with pytest.raises(ValueError, match="policy codes"):
        fp.build_case(tmp_path, "c", "d", ts[:1], bid[:1], bid[:1] + 8, 5, "EURUSD", [], 10, spec, 0, [], None, sc,
                      np.zeros(3, dtype=np.uint8))
    with pytest.raises(ValueError, match="bad case name"):
        fp.build_case(tmp_path, "c d", "d", ts[:1], bid[:1], bid[:1] + 8, 5, "EURUSD", [], 10, spec, 0, [], None, sc, None)
    with pytest.raises(ValueError, match="N must be"):
        fp.build_case(tmp_path, "c", "d", ts[:1], bid[:1], bid[:1] + 8, 5, "EURUSD", [], 15, spec, 0, [], None, sc, None)


def test_a_stressed_case_hands_the_ea_the_multiplier(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "H-01", "V2S1", "SWAP0")
    meta = json.loads((tmp_path / "F4S_H01_V2S1_SWAP0.json").read_text(encoding="utf-8"))
    assert meta["ea_inputs"]["InpSpreadMult"] == 1.5 and meta["ea_inputs"]["InpSlipSpreadMult"] == 0.5
    sbid, sask = fp.cost_model.stress_ticks(np.array([110_000]), np.array([110_010]), 1.5)
    assert np.array_equal(fp.unstress_bid(sbid, sask, 1.5), [110_000])


def test_a_perfect_ea_passes_and_corruptions_do_not(h01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = h01
    make_perfect_ea_output(work, name, tmp_path / "ok")
    res = fp.compare(work, name, tmp_path / "ok")
    assert res["verdict"] == "PASS" and [c["verdict"] for c in res["checks"]] == ["PASS"] * 4
    make_perfect_ea_output(work, name, tmp_path / "label")  # a wrong exit label
    ev = tmp_path / "label" / f"{name}.events.csv"
    ev.write_text(ev.read_text(encoding="ascii").replace("TIME_EXIT", "SIGNAL_EXIT", 1), encoding="ascii")
    assert next(c for c in fp.compare(work, name, tmp_path / "label")["checks"] if c["what"] == "events")["verdict"] == "UNEXPLAINED"
    make_perfect_ea_output(work, name, tmp_path / "atr")  # an ATR one unit off in the days table
    days = tmp_path / "atr" / f"{name}.days.csv"
    days.write_text(days.read_text(encoding="ascii").replace(",100000000,", ",100000001,", 1), encoding="ascii")
    assert next(c for c in fp.compare(work, name, tmp_path / "atr")["checks"] if c["what"] == "days")["verdict"] == "UNEXPLAINED"
    make_perfect_ea_output(work, name, tmp_path / "err")
    ev = tmp_path / "err" / f"{name}.events.csv"
    ev.write_text(ev.read_text(encoding="ascii") + "5,ERROR,-,0,0,0,UNEXPECTED_CLOSE_REASON:3\n", encoding="ascii")
    (tmp_path / "err" / f"{name}.costs.csv").unlink()
    res = fp.compare(work, name, tmp_path / "err")
    verdict = {c["what"]: c["verdict"] for c in res["checks"]}
    assert verdict["events"] == "UNEXPLAINED" and verdict["costs"] == "BLOCKED" and res["verdict"] == "UNEXPLAINED"
    make_perfect_ea_output(work, name, tmp_path / "ticks", ticks=149)
    integ = fp.compare(work, name, tmp_path / "ticks")["checks"][3]
    assert integ["verdict"] == "UNEXPLAINED" and any("saw 149" in p for p in integ["problems"])


def test_main_exit_code_follows_the_verdict(h01: tuple[Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    work, name = h01
    make_perfect_ea_output(work, name, tmp_path / "ok")
    assert fp.main(["compare", str(work), name, str(tmp_path / "ok")]) == 0
    assert "PASS" in capsys.readouterr().out
    make_perfect_ea_output(work, name, tmp_path / "bad", ticks=1)
    assert fp.main(["compare", str(work), name, str(tmp_path / "bad")]) == 1
    with pytest.raises(SystemExit):
        fp.main(["nonsense"])


def test_the_windows_table_type_is_the_f2_day() -> None:
    assert w.Day._fields[:6] == ("day_key", "t0_ms", "t1_ms", "exit_ms", "dst_offset_min", "rollover_ms")


def test_the_week_exit_column_is_the_calendar_friday_even_when_the_table_has_no_friday(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "H-18")
    rows = [r.split(",") for r in (tmp_path / "F4S_H18_BASE_SWAP0.windows.csv").read_text(encoding="ascii").strip().split("\n")[1:]]
    by_key = {r[0]: r for r in rows}
    assert "2016-06-03" not in by_key, "the catalogue closed that Friday"
    friday_exit = w.make_day(date(2016, 6, 3), "EURUSD").exit_ms
    assert all(int(by_key[k][7]) == friday_exit for k in ("2016-05-30", "2016-05-31", "2016-06-01", "2016-06-02"))
    events = fp.read_csv(tmp_path / "F4S_H18_BASE_SWAP0.ref.events.csv")
    assert events is not None and next(int(r[0]) for r in events if r[1] == "EXIT") == friday_exit


def test_n60_needs_three_warm_up_months_and_the_guard_comes_first(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(ValueError, match="at least 3 warm-up months"):
        fp.prepare(missing, missing / "c.json", "EURUSD", "2016-09", "60", "V2S1", "SWAP0", tmp_path / "o", "P0", 2)
    with pytest.raises(PermissionError):  # tier B before the warm-up rule: nothing is opened
        fp.prepare(missing, missing / "c.json", "EURUSD", "2017-04", "60", "V2S1", "SWAP0", tmp_path / "o", "P0", 1)
    with pytest.raises(FileNotFoundError):  # N = 10 with one warm-up month is accepted: the data is the first thing missing
        fp.prepare(missing, missing / "c.json", "EURUSD", "2016-09", "10", "V2S1", "SWAP0", tmp_path / "o", "P0", 1)
