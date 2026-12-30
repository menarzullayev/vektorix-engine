"""F1 parity harness (scripts/f1_parity.py): input files, reference log layout, tier-B guard, target semantics, comparison.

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

from vektorix.backtest import f1_windows as fw

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "f1_parity.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("f1_parity_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["f1_parity_script"] = mod
    spec.loader.exec_module(mod)
    return mod


fp = _load()

JOURNAL = (
    "CS\t0\t10:00:00.000\tTester\tF1S_F01_x10,M1: generating based on real ticks\n"
    "CS\t0\t10:00:00.001\tTester\tF1S_F01_x10,M1: real ticks begin from 2016.07.03 00:00:00\n"
    "CS\t0\t10:00:01.000\tTester\tF1S_F01_x10,M1: {ticks} ticks, 12 bars generated. Environment synchronized\n"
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
def f01(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    work = tmp_path_factory.mktemp("f1parity")
    fp.synthetic(work, "F-01")
    return work, "F1S_F01_BASE_SWAP0"


# ---------------------------------------------------------------- small helpers


def test_tp_variants_and_codes() -> None:
    assert fp.tp_variant("1") == Fraction(1) and fp.tp_variant("2") == Fraction(2) and fp.tp_variant("none") is None
    assert [fp.tp_code(fp.tp_variant(x)) for x in ("1", "2", "none")] == ["1", "2", "none"]


@pytest.mark.parametrize("bad", ["0.5", "3", "0", "-1", "None", ""])
def test_a_target_outside_the_registered_set_is_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="tp must be"):
        fp.tp_variant(bad)


@pytest.mark.parametrize("bad", ["a b", "x/y", "x\\y", "", "x;y"])
def test_case_names_are_restricted(bad: str) -> None:
    with pytest.raises(ValueError, match="bad case name"):
        fp.validate_name(bad)


# ---------------------------------------------------------------- tier B guard (negative tests)


@pytest.mark.parametrize(("month", "warm"), [("2017-04", 0), ("2017-04", 1), ("2018-01", 1), ("2016-01", 1), ("2015-12", 0)])
def test_months_outside_tier_b_are_refused_before_any_file_is_opened(tmp_path: Path, month: str, warm: int) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises((PermissionError, ValueError)):
        fp.prepare(missing, missing / "catalog.json", "EURUSD", month, "1", "V2S1", "SWAP0", tmp_path / "out", "P0", warm)
    assert not (tmp_path / "out").exists()


def test_the_last_tier_b_month_passes_the_guard(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(FileNotFoundError):  # the guard let it through: the first thing missing is the data itself
        fp.prepare(missing, missing / "catalog.json", "EURUSD", "2017-03", "1", "V2S1", "SWAP0", tmp_path / "out", "P0", 0)


def test_unknown_policy_symbol_and_target_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="policy"):
        fp.prepare(tmp_path, tmp_path / "c.json", "EURUSD", "2016-03", "1", "V2S1", "SWAP0", tmp_path / "o", "P3")
    with pytest.raises(ValueError, match="unknown symbol"):
        fp.prepare(tmp_path, tmp_path / "c.json", "USDJPY", "2016-03", "1", "V2S1", "SWAP0", tmp_path / "o")
    with pytest.raises(ValueError, match="tp must be"):
        fp.prepare(tmp_path, tmp_path / "c.json", "EURUSD", "2016-03", "3", "V2S1", "SWAP0", tmp_path / "o")


# ---------------------------------------------------------------- synthetic preparation


def test_synthetic_writes_every_input_file(f01: tuple[Path, str]) -> None:
    work, name = f01
    for suffix in ("windows.csv", "gaps.csv", "rollovers.csv", "ref.days.csv", "ref.events.csv", "ref.costs.csv", "json"):
        assert (work / f"{name}.{suffix}").is_file(), suffix
    assert not (work / f"{name}.policy.csv").exists()
    meta = json.loads((work / f"{name}.json").read_text(encoding="utf-8"))
    inp = meta["ea_inputs"]
    assert meta["ea"] == "F1_Parity" and meta["tp"] == "none" and inp["InpTp"] == 0
    assert inp["InpEndTicks"] == meta["ticks"] == 4954 and inp["InpEndMsc"] == meta["end_msc"]
    assert inp["InpSMed"] == 7 and inp["InpCostMult"] == 15 and inp["InpLateMs"] == 300_000 and inp["InpMinMinutes"] == 300
    assert inp["InpSpreadMult"] == 1.0 and inp["InpWindowsFile"] == f"f1\\{name}.windows.csv"
    assert inp["InpTradeFromMsc"] == meta["trade_from_msc"] > 0
    assert (work / f"{meta['data']}.tk").stat().st_size == 4954 * 24


def test_windows_csv_is_the_f1_day_table(f01: tuple[Path, str]) -> None:
    work, name = f01
    assert (work / f"{name}.windows.csv").read_text(encoding="utf-8").split("\n")[0] == ",".join(fw.CSV_HEADER)
    rows = fw.read_csv(work / f"{name}.windows.csv")
    assert len(rows) == 12 and rows[0].day_key == "2016-07-04"
    assert all(r.a1_ms - r.a0_ms == 7 * 3_600_000 and r.e1_ms - r.a1_ms == 5 * 3_600_000 for r in rows)


def test_reference_days_agree_with_the_hand_made_expectation(f01: tuple[Path, str]) -> None:
    work, name = f01
    days = fp.read_csv(work / f"{name}.ref.days.csv")
    assert days is not None and len(days) == 12
    by_key = {r[0]: r for r in days}
    assert by_key["2016-07-04"][6:] == ["SKIP", "WARMUP_DATA"]
    assert by_key["2016-07-05"][6:] == ["ENTRY", "SIGNAL"] and by_key["2016-07-05"][3:5] == ["110300", "110000"]
    assert by_key["2016-07-05"][1:3] == ["420", "420"]
    assert by_key["2016-07-13"][6:] == ["NO_SIGNAL", "THIN_WINDOW"] and by_key["2016-07-13"][2] == "299"
    assert by_key["2016-07-14"][6:] == ["NO_SIGNAL", "FLAT_RANGE"]
    assert by_key["2016-07-18"][6:] == ["SKIP", "SKIPPED_SIZE"]
    assert by_key["2016-07-11"][5] == "-1" and by_key["2016-07-05"][5] != "-1", "trigger_ts is -1 without a trigger"


def test_buffer_boundary_and_target_prices_in_the_written_reference(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "F-02")
    events = fp.read_csv(tmp_path / "F1S_F02_BASE_SWAP0.ref.events.csv")
    assert events is not None
    exits = [(r[2], r[3], r[6]) for r in events if r[1] == "EXIT"]
    assert exits[0] == ("L", "110617", "TP") and exits[1] == ("L", "110616", "TIME_EXIT")  # exactly the target / one point short
    assert exits[2] == ("S", "109693", "TP") and exits[3] == ("S", "109694", "TIME_EXIT")
    assert exits[4] == ("L", "110617", "TP"), "a bid far beyond the target still fills AT the target"
    assert exits[5][2] == "SL" and exits[6] == ("S", "109693", "TP")
    costs = fp.read_csv(tmp_path / "F1S_F02_BASE_SWAP0.ref.costs.csv")
    assert costs is not None and len(costs) == 8


def test_a_stressed_target_case_books_the_target_without_slippage_and_hands_the_ea_the_multiplier(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "F-02", "V2S1", "SWAP0")
    meta = json.loads((tmp_path / "F1S_F02_V2S1_SWAP0.json").read_text(encoding="utf-8"))
    assert meta["ea_inputs"]["InpSpreadMult"] == 1.5 and meta["ea_inputs"]["InpTp"] == 1
    assert meta["ea_inputs"]["InpSlipSpreadMult"] == 0.5
    events = fp.read_csv(tmp_path / "F1S_F02_V2S1_SWAP0.ref.events.csv")
    costs = fp.read_csv(tmp_path / "F1S_F02_V2S1_SWAP0.ref.costs.csv")
    assert events is not None and costs is not None
    exits = [r for r in events if r[1] == "EXIT"]
    assert len(exits) == len(costs)
    for ex, cost in zip(exits, costs, strict=True):
        assert (cost[2] == "0") == (ex[6] == "TP"), "a TP is booked at the target (exit slippage 0); every other exit slips"
    assert any(r[6] == "TP" for r in exits)


def test_target_variants_have_the_same_ticks(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "F-02")
    fp.synthetic(tmp_path, "F-02-T2")
    a = json.loads((tmp_path / "F1S_F02_BASE_SWAP0.json").read_text(encoding="utf-8"))
    b = json.loads((tmp_path / "F1S_F02T2_BASE_SWAP0.json").read_text(encoding="utf-8"))
    assert a["tp"] == "1" and b["tp"] == "2" and b["ea_inputs"]["InpTp"] == 2
    assert (tmp_path / f"{a['data']}.tk").read_bytes() == (tmp_path / f"{b['data']}.tk").read_bytes(), "same ticks, one target each"


def test_gap_records_are_written_and_block_the_right_days(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "F-04")
    meta = json.loads((tmp_path / "F1S_F04_BASE_SWAP0.json").read_text(encoding="utf-8"))
    assert meta["blocking_gaps"] == 4  # DAILY_BREAK and MICRO_GAP do not block
    days = fp.read_csv(tmp_path / "F1S_F04_BASE_SWAP0.ref.days.csv")
    assert days is not None and [r[7] for r in days] == ["SKIPPED_BLOCKED:gap"] * 2 + ["SIGNAL"] * 3


def test_policy_scenario_writes_the_policy_file_the_ea_reads(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "F-07")
    name = "F1S_F07_BASE_SWAP0"
    meta = json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8"))
    assert meta["policy_refused_ticks"] == 2 and meta["ea_inputs"]["InpPolicyFile"] == f"f1\\{name}.policy.csv"
    days = fp.read_csv(tmp_path / f"{name}.ref.days.csv")
    assert days is not None and [r[7] for r in days] == ["SKIPPED_BLOCKED:P2", "SIGNAL", "SKIPPED_BLOCKED:P3", "SIGNAL"]
    fp.synthetic(tmp_path, "F-01")  # a case without a policy removes a stale policy file of the same name
    assert not (tmp_path / "F1S_F01_BASE_SWAP0.policy.csv").exists()


def test_data_defect_labels_in_the_written_reference(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "F-03")
    events = fp.read_csv(tmp_path / "F1S_F03_BASE_SWAP0.ref.events.csv")
    assert events is not None
    assert [r[6] for r in events if r[1] == "EXIT"] == ["DATA_DEFECT", "SL_DATA_DEFECT", "TP_DATA_DEFECT", "TIME_EXIT"]


def test_last_tick_and_end_of_test(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "F-05")
    fp.synthetic(tmp_path, "F-06")
    days = fp.read_csv(tmp_path / "F1S_F05_BASE_SWAP0.ref.days.csv")
    assert days is not None and days[-1][6:] == ["SKIP", "LAST_TICK"]
    ev = fp.read_csv(tmp_path / "F1S_F06_BASE_SWAP0.ref.events.csv")
    assert ev is not None and ev[-1][6] == "END_OF_TEST"


def test_random_walk_names_and_variants(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "rw3t1", "V2S1", "SWAP0")
    meta = json.loads((tmp_path / "F1S_rw3t1_V2S1_SWAP0.json").read_text(encoding="utf-8"))
    assert meta["tp"] == "1" and meta["days"] == 40 and meta["ref_events"] > 40


def test_unknown_scenario_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown scenario"):
        fp.synthetic(tmp_path, "F-99")
    with pytest.raises(ValueError, match="unknown scenario"):
        fp.synthetic(tmp_path, "rw3t3")


def test_build_case_refuses_bad_inputs(tmp_path: Path) -> None:
    sc = fp.cost_model.scenario("BASE", "SWAP0", "EURUSD")
    spec = fp.f1.Spec(digits=5, contract_size=100_000.0, s_med=7)
    ts = np.array([1000, 900], dtype=np.int64)  # goes backwards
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


def test_build_case_refuses_a_case_whose_raw_bid_the_ea_could_not_recover(tmp_path: Path) -> None:
    sc = fp.cost_model.scenario("V2S1", "SWAP0", "EURUSD")
    spec = fp.f1.Spec(digits=5, contract_size=100_000.0, s_med=7)
    ts = np.array([1000, 2000], dtype=np.int64)
    raw = np.array([110_000, 110_000], dtype=np.int64)
    sbid, sask = fp.cost_model.stress_ticks(raw, raw + 8, 1.5)
    with pytest.raises(ValueError, match="cannot be recovered"):
        fp.build_case(tmp_path, "c", "d", ts, sbid, sask, 5, "EURUSD", [], Fraction(1), spec, 0, [], None, sc, None, raw_bid=raw + 1)
    with pytest.raises(ValueError, match="raw bids"):
        fp.build_case(tmp_path, "c", "d", ts, sbid, sask, 5, "EURUSD", [], Fraction(1), spec, 0, [], None, sc, None, raw_bid=raw[:1])


def test_the_tick_file_is_shared_by_name_and_rewritten_only_when_the_data_changed(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "F-02")
    tk = tmp_path / "F1S_F02_x10.tk"
    marker = tmp_path / "F1S_F02_x10.imported"
    marker.write_text("done", encoding="ascii")
    fp.synthetic(tmp_path, "F-02")  # same ticks: the hand-over and its import marker stay
    assert tk.is_file() and marker.is_file()
    tk.write_bytes(tk.read_bytes()[:-24])  # the data under the same name changed
    fp.synthetic(tmp_path, "F-02")
    assert tk.stat().st_size == 3385 * 24 and not marker.exists(), "rewritten, and the custom symbol must be imported again"


# ---------------------------------------------------------------- comparison (negative tests: the verdict must fail)


def test_a_perfect_ea_passes_every_table(f01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = f01
    make_perfect_ea_output(work, name, tmp_path / "out")
    res = fp.compare(work, name, tmp_path / "out")
    assert res["verdict"] == "PASS"
    assert [c["verdict"] for c in res["checks"]] == ["PASS"] * 4
    assert res["checks"][1]["rows_equal"] == 13


def test_a_target_price_one_point_off_is_unexplained(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "F-02")
    name = "F1S_F02_BASE_SWAP0"
    make_perfect_ea_output(tmp_path, name, tmp_path / "out")
    path = tmp_path / "out" / f"{name}.events.csv"
    path.write_text(path.read_text(encoding="ascii").replace(",EXIT,L,110617,", ",EXIT,L,110618,", 1), encoding="ascii")
    events = next(c for c in fp.compare(tmp_path, name, tmp_path / "out")["checks"] if c["what"] == "events")
    assert events["verdict"] == "UNEXPLAINED" and events["rows_different"] == 1


def test_a_wrong_exit_label_and_a_missing_day_row_are_unexplained(f01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = f01
    make_perfect_ea_output(work, name, tmp_path / "out")
    events = tmp_path / "out" / f"{name}.events.csv"
    events.write_text(events.read_text(encoding="ascii").replace("TIME_EXIT", "TP", 1), encoding="ascii")
    days = tmp_path / "out" / f"{name}.days.csv"
    days.write_text("\n".join(days.read_text(encoding="ascii").splitlines()[:-1]) + "\n", encoding="ascii")
    verdict = {c["what"]: c["verdict"] for c in fp.compare(work, name, tmp_path / "out")["checks"]}
    assert verdict["events"] == "UNEXPLAINED" and verdict["days"] == "UNEXPLAINED" and verdict["costs"] == "PASS"


def test_a_cost_row_with_exit_slippage_on_a_target_is_unexplained(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "F-02", "V2S1", "SWAP0")
    name = "F1S_F02_V2S1_SWAP0"
    make_perfect_ea_output(tmp_path, name, tmp_path / "out")
    path = tmp_path / "out" / f"{name}.costs.csv"
    rows = path.read_text(encoding="ascii").splitlines()
    cells = rows[1].split(",")
    cells[2] = "5"  # slippage booked on a target fill: the limit must book at its price
    rows[1] = ",".join(cells)
    path.write_text("\n".join(rows) + "\n", encoding="ascii")
    costs = next(c for c in fp.compare(tmp_path, name, tmp_path / "out")["checks"] if c["what"] == "costs")
    assert costs["verdict"] == "UNEXPLAINED"


def test_an_error_event_and_a_missing_log_do_not_pass(f01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = f01
    make_perfect_ea_output(work, name, tmp_path / "out")
    path = tmp_path / "out" / f"{name}.events.csv"
    path.write_text(path.read_text(encoding="ascii") + "5,ERROR,-,0,0,0,NO_END_TICK\n", encoding="ascii")
    (tmp_path / "out" / f"{name}.costs.csv").unlink()
    res = fp.compare(work, name, tmp_path / "out")
    verdict = {c["what"]: c["verdict"] for c in res["checks"]}
    assert verdict["events"] == "UNEXPLAINED" and verdict["costs"] == "BLOCKED" and res["verdict"] == "UNEXPLAINED"


def test_tick_count_and_day_rows_must_hold(f01: tuple[Path, str], tmp_path: Path) -> None:
    work, name = f01
    make_perfect_ea_output(work, name, tmp_path / "a", ticks=153)
    integ = fp.compare(work, name, tmp_path / "a")["checks"][3]
    assert integ["verdict"] == "UNEXPLAINED" and any("saw 153" in p for p in integ["problems"])
    make_perfect_ea_output(work, name, tmp_path / "b", journal_ticks=150)
    assert fp.compare(work, name, tmp_path / "b")["checks"][3]["verdict"] == "UNEXPLAINED"
    make_perfect_ea_output(work, name, tmp_path / "c")
    meta = tmp_path / "c" / f"{name}.meta.csv"
    meta.write_text(meta.read_text(encoding="ascii").replace("day_rows,12", "day_rows,11"), encoding="ascii")
    integ = fp.compare(work, name, tmp_path / "c")["checks"][3]
    assert integ["verdict"] == "UNEXPLAINED" and any("days rows" in p for p in integ["problems"])


def test_main_exit_code_follows_the_verdict(f01: tuple[Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    work, name = f01
    make_perfect_ea_output(work, name, tmp_path / "ok")
    assert fp.main(["compare", str(work), name, str(tmp_path / "ok")]) == 0
    assert "PASS" in capsys.readouterr().out
    make_perfect_ea_output(work, name, tmp_path / "bad", ticks=1)
    assert fp.main(["compare", str(work), name, str(tmp_path / "bad")]) == 1
    with pytest.raises(SystemExit):
        fp.main(["nonsense"])


# ---------------------------------------------------------------- D-109: the raw ask


@pytest.mark.parametrize("mult", [1.0, 1.5, 2.0, 3.0])
def test_unstress_ask_inverts_stress_ticks_on_every_spread(mult: float) -> None:
    rng = np.random.default_rng(5)
    spread = np.concatenate([np.arange(-12, 400), rng.integers(-5, 3000, 5000)])
    bid = rng.integers(100_000, 130_000, len(spread)).astype(np.int64)
    ask = bid + spread
    sbid, sask = fp.cost_model.stress_ticks(bid, ask, mult)
    assert np.array_equal(fp.unstress_ask(sbid, sask, mult), ask)
    assert np.array_equal(fp.unstress_bid(sbid, sask, mult), bid)


def test_build_case_refuses_a_raw_ask_the_ea_could_not_recover(tmp_path: Path) -> None:
    sc = fp.cost_model.scenario("V2S1", "SWAP0", "EURUSD")
    spec = fp.f1.Spec(digits=5, contract_size=100_000.0, s_med=7)
    ts = np.array([1000, 2000], dtype=np.int64)
    raw = np.array([110_000, 110_000], dtype=np.int64)
    sbid, sask = fp.cost_model.stress_ticks(raw, raw + 8, 1.5)
    with pytest.raises(ValueError, match="raw ask cannot be recovered"):
        fp.build_case(tmp_path, "c", "d", ts, sbid, sask, 5, "EURUSD", [], Fraction(1), spec, 0, [], None, sc, None, raw_bid=raw, raw_ask=raw + 9)
    with pytest.raises(ValueError, match="raw asks"):
        fp.build_case(tmp_path, "c", "d", ts, sbid, sask, 5, "EURUSD", [], Fraction(1), spec, 0, [], None, sc, None, raw_bid=raw, raw_ask=raw[:1])


def test_the_ask_trigger_and_raw_l3_decisions_do_not_depend_on_the_cost_view(tmp_path: Path) -> None:
    fp.synthetic(tmp_path, "F-08")
    fp.synthetic(tmp_path, "F-08", "V2S1", "SWAP0")
    base = fp.read_csv(tmp_path / "F1S_F08_BASE_SWAP0.ref.days.csv")
    stressed = fp.read_csv(tmp_path / "F1S_F08_V2S1_SWAP0.ref.days.csv")
    assert base is not None and stressed is not None and base == stressed, "the same days trade, the same trigger ticks"
    assert [r[6:] for r in base] == [["NO_SIGNAL", "NO_BREAK"], ["ENTRY", "SIGNAL"], ["SKIP", "SKIPPED_COST"], ["SKIP", "SKIPPED_COST"],
                                     ["ENTRY", "SIGNAL"], ["SKIP", "SKIPPED_COST"], ["SKIP", "SKIPPED_COST"], ["ENTRY", "SIGNAL"],
                                     ["SKIP", "SKIPPED_BEYOND_LEVEL"]]
