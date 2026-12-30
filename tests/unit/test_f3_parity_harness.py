"""F3 parity harness (scripts/f3_parity.py): input files, reference log layout, tier-B guard, target semantics, comparison.

No MT5 is needed: the EA's output is simulated by copying the reference files (a perfect EA) or by corrupting them.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from fractions import Fraction
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

from vektorix.backtest import f2_windows as w

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "f3_parity.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("f3_parity_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["f3_parity_script"] = mod
    spec.loader.exec_module(mod)
    return mod


fp = _load()

JOURNAL = (
    "CS\t0\t10:00:00.000\tTester\tF3S_G01_x10,M1: generating based on real ticks\n"
    "CS\t0\t10:00:00.001\tTester\tF3S_G01_x10,M1: real ticks begin from 2016.06.01 00:00:00\n"
    "CS\t0\t10:00:01.000\tTester\tF3S_G01_x10,M1: {ticks} ticks, 12 bars generated. Environment synchronized\n"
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
def g01(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    work = tmp_path_factory.mktemp("f3parity")
    fp.synthetic(work, "G-01")
    return work, "F3S_G01_BASE_SWAP0"


def test_m_variants_and_codes() -> None:
    assert [fp.m_code(fp.m_fraction(x)) for x in ("1.0", "1.5", "2.0")] == ["10", "15", "20"]
    assert fp.m_fraction("1.5") == Fraction(3, 2)


@pytest.mark.parametrize("bad", ["0.5", "3", "1", "2", "", "-1.0"])
def test_m_outside_the_registered_set_is_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="m must be"):
        fp.m_fraction(bad)


@pytest.mark.parametrize("bad", ["a b", "x/y", "x\\y", "", "x;y"])
def test_case_names_are_restricted(bad: str) -> None:
    with pytest.raises(ValueError, match="bad case name"):
        fp.validate_name(bad)


@pytest.mark.parametrize(("month", "warm"), [("2017-04", 1), ("2018-01", 1), ("2016-01", 1), ("2015-12", 1)])
def test_months_outside_tier_b_are_refused_before_any_file_is_opened(tmp_path: Path, month: str, warm: int) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(PermissionError):
        fp.prepare(missing, missing / "catalog.json", "EURUSD", month, "1.0", "V2S1", "SWAP0", tmp_path / "out", "P0", warm)
    assert not (tmp_path / "out").exists()


def test_the_last_tier_b_month_passes_the_guard(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(FileNotFoundError):  # the guard let it through: the first thing missing is the data itself
        fp.prepare(missing, missing / "catalog.json", "EURUSD", "2017-03", "1.0", "V2S1", "SWAP0", tmp_path / "out", "P0", 1)


def test_unknown_policy_symbol_m_and_warmup_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="policy"):
        fp.prepare(tmp_path, tmp_path / "c.json", "EURUSD", "2016-03", "1.0", "V2S1", "SWAP0", tmp_path / "o", "P3")
    with pytest.raises(ValueError, match="unknown symbol"):
        fp.prepare(tmp_path, tmp_path / "c.json", "USDJPY", "2016-03", "1.0", "V2S1", "SWAP0", tmp_path / "o")
    with pytest.raises(ValueError, match="m must be"):
        fp.prepare(tmp_path, tmp_path / "c.json", "EURUSD", "2016-03", "3.0", "V2S1", "SWAP0", tmp_path / "o")
    with pytest.raises(ValueError, match="warm-up"):
        fp.prepare(tmp_path, tmp_path / "c.json", "EURUSD", "2016-03", "1.0", "V2S1", "SWAP0", tmp_path / "o", "P0", 0)


def test_synthetic_writes_every_input_file(g01: tuple[Path, str]) -> None:
    work, name = g01
    for suffix in ("windows.csv", "gaps.csv", "rollovers.csv", "ref.days.csv", "ref.events.csv", "ref.costs.csv", "json"):
        assert (work / f"{name}.{suffix}").is_file(), suffix
    assert not (work / f"{name}.policy.csv").exists()
    meta = json.loads((work / f"{name}.json").read_text(encoding="utf-8"))
    inp = meta["ea_inputs"]
    assert meta["ea"] == "F3_Parity" and meta["m"] == "1" and (inp["InpMNum"], inp["InpMDen"]) == (1, 1)
    assert inp["InpEndTicks"] == meta["ticks"] == 7281 and inp["InpM20Days"] == 20 and inp["InpMinMinutes"] == 300
    assert inp["InpWindowsFile"] == f"f3\\{name}.windows.csv" and inp["InpSpreadMult"] == 1.0
    assert (work / f"{meta['data']}.tk").stat().st_size == 7281 * 24


def test_windows_csv_is_the_f2_day_table(g01: tuple[Path, str]) -> None:
    work, name = g01
    rows = w.read_csv(work / f"{name}.windows.csv")
    assert len(rows) == 31 and rows[0].day_key == "2016-06-01"


def test_reference_days_agree_with_the_hand_made_expectation(g01: tuple[Path, str]) -> None:
    work, name = g01
    days = fp.read_csv(work / f"{name}.ref.days.csv")
    assert days is not None and len(days) == 31
    assert all(r[10] == "WARMUP_M20" and r[7] == "nan" for r in days[:20])
    d0 = days[20]
    assert d0[7] == "300.000000" and d0[9:] == ["ENTRY", "SIGNAL"] and d0[2] == "110000" and d0[3] == "2"
    assert days[21][9:] == ["NO_SIGNAL", "NO_TRIGGER"] and days[27][9:] == ["NO_SIGNAL", "NO_OPEN"]
    assert days[21][8] == "-1" and d0[8] != "-1", "trigger_ts is -1 without a trigger"


def test_targets_are_booked_at_the_open_without_slippage(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "G-01", "V2S1", "SWAP0")
    name = "F3S_G01_V2S1_SWAP0"
    events = fp.read_csv(tmp_path / f"{name}.ref.events.csv")
    costs = fp.read_csv(tmp_path / f"{name}.ref.costs.csv")
    assert events is not None and costs is not None
    exits = [r for r in events if r[1] == "EXIT"]
    assert any(r[6] == "TP" for r in exits) and all(r[3] == "110000" for r in exits if r[6] == "TP")
    for ex, cost in zip(exits, costs, strict=True):
        assert (cost[2] == "0") == (ex[6] == "TP")


@pytest.mark.parametrize(("scen", "dist", "m"), [("G-01", 150, "1"), ("G-01-M15", 225, "3/2"), ("G-01-M20", 300, "2")])
def test_stop_distance_follows_the_integer_rule(tmp_path: Path, scen: str, dist: int, m: str) -> None:
    fp.synthetic(tmp_path, scen)
    name = f"F3S_{scen.replace('-', '')}_BASE_SWAP0"
    events = fp.read_csv(tmp_path / f"{name}.ref.events.csv")
    assert events is not None
    first = next(r for r in events if r[1] == "ENTRY")
    assert abs(int(first[3]) - int(first[4])) == dist
    assert json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8"))["m"] == m


def test_median_half_up_and_ceil_threshold(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "G-09")
    days = fp.read_csv(tmp_path / "F3S_G09_BASE_SWAP0.ref.days.csv")
    assert days is not None
    assert days[20][7] == "301.000000" and days[20][9:] == ["NO_SIGNAL", "NO_TRIGGER"] and days[21][9:] == ["ENTRY", "SIGNAL"]
    assert days[-1][7] == "301.000000", "the thin sessions stayed out of the history"


def test_data_defect_labels_gaps_policy_and_ends(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "G-04")
    ev = fp.read_csv(tmp_path / "F3S_G04_BASE_SWAP0.ref.events.csv")
    assert ev is not None and [r[6] for r in ev if r[1] == "EXIT"] == ["DATA_DEFECT", "SL_DATA_DEFECT", "TP_DATA_DEFECT", "TIME_EXIT"]
    fp.synthetic(tmp_path, "G-05")
    meta = json.loads((tmp_path / "F3S_G05_BASE_SWAP0.json").read_text(encoding="utf-8"))
    assert meta["blocking_gaps"] == 4
    days = fp.read_csv(tmp_path / "F3S_G05_BASE_SWAP0.ref.days.csv")
    assert days is not None and [r[10] for r in days[20:]] == ["SKIPPED_BLOCKED:gap"] * 2 + ["SIGNAL"] * 3
    fp.synthetic(tmp_path, "G-08")
    name = "F3S_G08_BASE_SWAP0"
    meta = json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8"))
    assert meta["policy_refused_ticks"] == 2 and meta["ea_inputs"]["InpPolicyFile"] == f"f3\\{name}.policy.csv"
    fp.synthetic(tmp_path, "G-06")
    fp.synthetic(tmp_path, "G-07")
    d6 = fp.read_csv(tmp_path / "F3S_G06_BASE_SWAP0.ref.days.csv")
    e7 = fp.read_csv(tmp_path / "F3S_G07_BASE_SWAP0.ref.events.csv")
    assert d6 is not None and d6[-1][9:] == ["SKIP", "LAST_TICK"] and e7 is not None and e7[-1][6] == "END_OF_TEST"
    fp.synthetic(tmp_path, "G-02")
    fp.synthetic(tmp_path, "G-03")
    d2 = fp.read_csv(tmp_path / "F3S_G02_BASE_SWAP0.ref.days.csv")
    d3 = fp.read_csv(tmp_path / "F3S_G03_BASE_SWAP0.ref.days.csv")
    assert d2 is not None and [r[10] for r in d2[20:]] == ["WARMUP_DATA", "SKIPPED_COST"]
    assert d3 is not None and d3[-1][10] == "SKIPPED_SIZE"


def test_random_walk_names_and_variants(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "rw3m15", "V2S1", "SWAP0")
    meta = json.loads((tmp_path / "F3S_rw3m15_V2S1_SWAP0.json").read_text(encoding="utf-8"))
    assert meta["m"] == "3/2" and meta["days"] == 100


def test_unknown_scenario_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown scenario"):
        fp.synthetic(tmp_path, "G-99")
    with pytest.raises(ValueError, match="unknown scenario"):
        fp.synthetic(tmp_path, "rw3m30")


def test_build_case_refuses_bad_inputs(tmp_path: Path) -> None:
    sc = fp.cost_model.scenario("BASE", "SWAP0", "EURUSD")
    spec = fp.f3.make_spec(5, 100_000.0, 7)
    ts = np.array([1000, 900], dtype=np.int64)
    bid = np.array([110_000, 110_000], dtype=np.int64)
    with pytest.raises(ValueError, match="goes backwards"):
        fp.build_case(tmp_path, "c", "d", ts, bid, bid + 8, 5, "EURUSD", [], Fraction(1), spec, 0, [], None, sc, None)
    with pytest.raises(ValueError, match="trade_from"):
        fp.build_case(tmp_path, "c", "d", ts[:1], bid[:1], bid[:1] + 8, 5, "EURUSD", [], Fraction(1), spec, 5, [], None, sc, None)
    with pytest.raises(ValueError, match="policy codes"):
        fp.build_case(tmp_path, "c", "d", ts[:1], bid[:1], bid[:1] + 8, 5, "EURUSD", [], Fraction(1), spec, 0, [], None, sc,
                      np.zeros(3, dtype=np.uint8))
    with pytest.raises(ValueError, match="bad case name"):
        fp.build_case(tmp_path, "c d", "d", ts[:1], bid[:1], bid[:1] + 8, 5, "EURUSD", [], Fraction(1), spec, 0, [], None, sc, None)


def test_a_perfect_ea_passes_and_corruptions_do_not(g01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = g01
    make_perfect_ea_output(work, name, tmp_path / "ok")
    res = fp.compare(work, name, tmp_path / "ok")
    assert res["verdict"] == "PASS" and [c["verdict"] for c in res["checks"]] == ["PASS"] * 4
    make_perfect_ea_output(work, name, tmp_path / "px")  # target exit one point off
    path = tmp_path / "px" / f"{name}.events.csv"
    path.write_text(path.read_text(encoding="ascii").replace(",EXIT,S,110000,", ",EXIT,S,109999,", 1), encoding="ascii")
    assert next(c for c in fp.compare(work, name, tmp_path / "px")["checks"] if c["what"] == "events")["verdict"] == "UNEXPLAINED"
    make_perfect_ea_output(work, name, tmp_path / "day")  # a day row missing
    days = tmp_path / "day" / f"{name}.days.csv"
    lines = days.read_text(encoding="ascii").splitlines()
    days.write_text("\n".join(lines[:-1]) + "\n", encoding="ascii")
    assert next(c for c in fp.compare(work, name, tmp_path / "day")["checks"] if c["what"] == "days")["verdict"] == "UNEXPLAINED"
    make_perfect_ea_output(work, name, tmp_path / "err")
    ev = tmp_path / "err" / f"{name}.events.csv"
    ev.write_text(ev.read_text(encoding="ascii") + "5,ERROR,-,0,0,0,T0_TICK_TRIGGER\n", encoding="ascii")
    (tmp_path / "err" / f"{name}.costs.csv").unlink()
    res = fp.compare(work, name, tmp_path / "err")
    verdict = {c["what"]: c["verdict"] for c in res["checks"]}
    assert verdict["events"] == "UNEXPLAINED" and verdict["costs"] == "BLOCKED" and res["verdict"] == "UNEXPLAINED"
    make_perfect_ea_output(work, name, tmp_path / "ticks", ticks=153)
    integ = fp.compare(work, name, tmp_path / "ticks")["checks"][3]
    assert integ["verdict"] == "UNEXPLAINED" and any("saw 153" in p for p in integ["problems"])


def test_main_exit_code_follows_the_verdict(g01: tuple[Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    work, name = g01
    make_perfect_ea_output(work, name, tmp_path / "ok")
    assert fp.main(["compare", str(work), name, str(tmp_path / "ok")]) == 0
    assert "PASS" in capsys.readouterr().out
    make_perfect_ea_output(work, name, tmp_path / "bad", ticks=1)
    assert fp.main(["compare", str(work), name, str(tmp_path / "bad")]) == 1
    with pytest.raises(SystemExit):
        fp.main(["nonsense"])


def test_ticks_at_t0_never_trigger_in_the_written_reference(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "G-10")
    days = fp.read_csv(tmp_path / "F3S_G10_BASE_SWAP0.ref.days.csv")
    assert days is not None
    assert [r[9:] for r in days[20:]] == [["NO_SIGNAL", "NO_TRIGGER"], ["ENTRY", "SIGNAL"], ["ENTRY", "SIGNAL"]]
    assert days[20][3] == "3"  # the ticks at t0 count in the session statistics
