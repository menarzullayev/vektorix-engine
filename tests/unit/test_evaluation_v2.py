"""Wave-2 evaluation (vektorix.backtest.evaluation_v2, scripts/is_evaluate_v2.py): G9, the file layout, the report.

The end-to-end part writes SYNTHETIC result files (random walks dated 2017-03 / 2017-04 in a temporary folder, run through
``scripts/family_trial_run.py``); no real data is read.
"""

from __future__ import annotations

import gzip
import importlib.util
import json
import shutil
import sys
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

from tests.unit import _family_synth as fs
from vektorix.backtest import evaluation as ev
from vektorix.backtest import evaluation_v2 as e2
from vektorix.backtest import family_trials as ft

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"{name}_script", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"{name}_script"] = mod
    spec.loader.exec_module(mod)
    return mod


runner = _load("family_trial_run")
cli = _load("is_evaluate_v2")


# ---------------------------------------------------------------------------------------------------------------- G9


@pytest.mark.parametrize(("entries", "defects", "unexplained"), [(100, 0, False), (100, 1, False), (100, 2, False), (100, 3, True),
                                                                (50, 1, False), (49, 1, True), (200, 4, False), (200, 5, True),
                                                                (1, 0, False), (1, 1, True), (0, 0, False)])
def test_g9_boundary_is_more_than_two_percent(entries: int, defects: int, unexplained: bool) -> None:
    got = e2.g9_assess(entries, defects)
    assert got["unexplained"] is unexplained and got["share_text"] == f"{defects}/{entries}"


def test_g9_share_is_exact_not_float() -> None:
    assert e2.g9_assess(3, 0)["unexplained"] is False and e2.g9_assess(150, 3)["unexplained"] is False
    assert e2.g9_assess(149, 3)["unexplained"] is True


@pytest.mark.parametrize(("entries", "defects"), [(-1, 0), (3, -1), (2, 3)])
def test_g9_rejects_impossible_counts(entries: int, defects: int) -> None:
    with pytest.raises(ValueError, match=r"negative|only"):
        e2.g9_assess(entries, defects)


def _events(entries: int, **exits: int) -> list[tuple[object, ...]]:
    rows: list[tuple[object, ...]] = [(i, i, "ENTRY", "L", 1, 0, 1, "SIGNAL") for i in range(entries)]
    for reason, n in exits.items():
        rows += [(i, i, "EXIT", "L", 1, 0, 1, reason) for i in range(n)]
    return rows


def test_g9_counts_the_three_data_defect_names_and_nothing_else() -> None:
    got = e2.g9_of_event_rows(_events(100, DATA_DEFECT=1, SL_DATA_DEFECT=1, TP_DATA_DEFECT=1, SL=20, TP=10, TIME_EXIT=30))
    assert (got["entries"], got["data_defect_exits"], got["unexplained"]) == (100, 3, True)
    ok = e2.g9_of_event_rows(_events(100, DATA_DEFECT=1, TP_DATA_DEFECT=1, SL=50, SIGNAL_EXIT=5, END_OF_TEST=1))
    assert ok["data_defect_exits"] == 2 and ok["unexplained"] is False
    assert e2.g9_of_event_rows([*_events(5), (0, 0, "SKIP", "L", 1, 0, 0, "SKIPPED_COST")])["entries"] == 5


def _job(name: str, entries: int, defects: int | None) -> e2.JobResultV2:
    job = e2.JobResultV2(name, "T", ev.View(), [])
    job.g9 = None if defects is None else e2.g9_assess(entries, defects)
    return job


def test_gate_g9_reads_every_gate_view_by_default_and_names_the_failing_job() -> None:
    views = {"acceptance": _job("acc", 100, 2), "ss06b": _job("alt", 100, 3), "p2": _job("p2", 100, 0)}
    gate = e2.gate_g9(views)
    assert gate["id"] == "G9" and gate["passed"] is False and "alt" in gate["note"] and "UNEXPLAINED" in gate["note"]
    assert gate["value"]["acceptance"]["share_text"] == "2/100"
    assert e2.gate_g9(views, "acceptance")["passed"] is True
    views["ss06b"] = _job("alt", 100, 2)
    assert e2.gate_g9(views)["passed"] is True


def test_gate_g9_without_an_acceptance_count_does_not_pass() -> None:
    assert e2.gate_g9({"acceptance": None, "ss06b": None, "p2": None})["passed"] is False
    assert e2.gate_g9({"acceptance": _job("a", 0, None)})["passed"] is False
    zero = e2.gate_g9({"acceptance": _job("a", 0, 0), "ss06b": _job("b", 0, 0), "p2": _job("c", 0, 0)})
    assert zero["passed"] is True and "entries = 0" in zero["note"]
    # L-12: a view the gate reads that has no event log is no longer waved through
    partial = e2.gate_g9({"acceptance": _job("a", 100, 0), "ss06b": None, "p2": _job("c", 100, 0)})
    assert partial["passed"] is False and "ss06b" in partial["note"]
    assert e2.gate_g9({"acceptance": _job("a", 100, 0), "ss06b": None}, "acceptance")["passed"] is True  # diagnostic scope reads one view
    with pytest.raises(ValueError, match="g9_scope"):
        e2.gate_g9({}, "everything")


def test_gate_list_and_labels_keep_g0_to_g8_and_add_g9() -> None:
    assert (*ev.GATES, "G9") == e2.GATES_V2
    assert e2.GATE_LABEL_V2["G9"] == "UNEXPLAINED" and e2.GATE_LABEL_V2["G1"] == "INSUFFICIENT SAMPLE"
    assert e2.ParamsV2().n_trials is None and e2.ParamsV2().expect_window == "is"


def test_view_parameters_make_the_cost_views_pluggable() -> None:
    v = e2.views_v2(e2.ParamsV2(accept_cost="V2S1", accept_swap="SWAP0", g3_cost="SS06B"))
    assert (v["acceptance"].cost, v["acceptance"].swap, v["acceptance"].policy) == ("V2S1", "SWAP0", "P0")
    assert (v["ss06b"].cost, v["ss06b"].swap) == ("SS06B", "SWAP0") and v["p2"].policy == "P2" and v["p2"].cost == "V2S1"


def _metrics_job(name: str, pf: float, exp: float) -> e2.JobResultV2:
    job = e2.JobResultV2(name, "T", ev.View(), [])
    job.metrics = {"profit_factor": pf, "expectancy_usd": exp, "n_trades": 300}
    return job


def test_p3_veto_positive_a_sign_change_under_p3_is_data_sensitive() -> None:
    p0, p2 = _metrics_job("p0", 1.40, 5.0), _metrics_job("p2", 1.38, 4.8)
    assert ev.gate_g6(p0, p2, None)["passed"] is True
    agree = ev.gate_g6(p0, p2, _metrics_job("p3", 1.41, 5.1))
    assert agree["passed"] is True and agree["value"]["p3_veto"] is False
    flipped = ev.gate_g6(p0, p2, _metrics_job("p3", 0.90, -3.0))
    assert flipped["passed"] is False and flipped["value"]["p3_veto"] is True and "veto" in flipped["note"]
    far = ev.gate_g6(p0, p2, _metrics_job("p3", 1.80, 9.0))  # same sign, profit factor differs by more than 0.15
    assert far["passed"] is False and far["value"]["p3_veto"] is True


def test_p3_never_rescues_a_failing_trial() -> None:
    unstable = ev.gate_g6(_metrics_job("p0", 1.40, 5.0), _metrics_job("p2", 1.00, -1.0), _metrics_job("p3", 1.40, 5.0))
    assert unstable["passed"] is False and unstable["value"]["stable_p0_p2"] is False and unstable["value"]["p3_veto"] is False
    # G9 does not read P3: an UNEXPLAINED P2 stays UNEXPLAINED whatever P3 says, and a bad P3 adds no G9 failure
    views = {"acceptance": _job("acc", 100, 0), "ss06b": _job("alt", 100, 0), "p2": _job("p2", 100, 3), "p3": _job("p3", 100, 0)}
    assert e2.gate_g9(views)["passed"] is False
    views["p2"] = _job("p2", 100, 2)
    views["p3"] = _job("p3", 100, 50)
    gate = e2.gate_g9(views)
    assert gate["passed"] is True and "p3" not in gate["value"]


@pytest.mark.parametrize("bad", ["ss06b", "p2"])
def test_g9_gate_views_a_share_of_3_percent_in_the_g3_view_or_p2_is_unexplained(bad: str) -> None:
    views = {"acceptance": _job("acc", 100, 2), "ss06b": _job("alt", 100, 2), "p2": _job("p2", 100, 2)}
    assert e2.gate_g9(views)["passed"] is True
    views[bad] = _job(bad, 100, 3)
    gate = e2.gate_g9(views)
    assert gate["passed"] is False and bad in gate["note"] and gate["threshold"]["scope"] == "gate_views"
    assert e2.gate_g9(views, "acceptance")["passed"] is True  # the diagnostic scope ignores them: not for the prereg
    assert e2.ParamsV2().g9_scope == "gate_views"


def test_p3_is_a_required_view_on_the_acceptance_cost_view() -> None:
    v = e2.views_v2(e2.ParamsV2())
    assert v["p3"].policy == "P3" and v["p3"].cost == v["acceptance"].cost and v["p3"].swap == v["acceptance"].swap
    assert v["p3"].label().endswith(".P3")


# ---------------------------------------------------------------------------------------------------------------- end to end


TRIALS = ("F1-EURUSD-tp1", "F1-EURUSD-tp2", "F1-EURUSD-tpnone", "F4-GBPUSD-N10")
VIEWS = (("SS06A", "W1", "P0", "G90"), ("SS06B", "W1", "P0", "G90"), ("SS06A", "W1", "P2", "G90"), ("SS06A", "W1", "P3", "G90"))
ACC = "SS06A.W1.G90"


@pytest.fixture(scope="module")
def wave(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("wave2")
    sc = fs.scenario("F1", date(2017, 3, 1))
    first, last = fs.write_curated(base / "curated", "EURUSD", sc.ts, sc.bid, sc.ask, 5)
    # F4 on GBPUSD: positions are held over the weekday rollovers (a real W1 swap) and one of them over a 30-hour hole in mid-April, a market
    # closure in the catalogue (a real G90 shift and a G90P permanent charge)
    sc4 = fs.scenario("F4", date(2017, 3, 1))
    ts4, bid4, ask4 = fs.holey(sc4, (2017, 4, 11, 3), (2017, 4, 12, 9))
    fs.write_curated(base / "curated", "GBPUSD", ts4, bid4, ask4, 5)
    catalog = fs.write_catalog(base / "catalog.json", sc.ts, more={"GBPUSD": ts4})
    rates = fs.write_rates(base / "policy_rates.csv")
    m_file = base / "m.json"
    m_file.write_text(json.dumps({"EURUSD": 0.01, "GBPUSD": 0.012}), encoding="utf-8")
    full = ft.build_registry()
    reg = {**full, "trials": [t for t in full["trials"] if t["id"] in TRIALS], "trial_count": len(TRIALS),
           "windows": {**full["windows"], "is": f"{last}..{last}"}}
    reg_path = base / "registry.json"
    reg_path.write_text(json.dumps(reg), encoding="utf-8")
    root = base / "results"
    jobs = [(t, *v) for t in TRIALS for v in VIEWS] + [("F4-GBPUSD-N10", "SS06A", "W1", "P0", "G90P")]  # + the report-only permanent-shift view
    for trial, cost, swap, policy, gap in jobs:
        name = f"{trial}.reference.{cost}.{swap}.{gap}" + ("" if policy == "P0" else f".{policy}")
        out = root / "res" / f"{name}.json"
        code = runner.main(["--curated", str(base / "curated"), "--catalog", str(catalog), "--window", "is", "--months", f"{first}:{last}",
                            "--registry", str(reg_path), "--trial", trial, "--cost", cost, "--swap", swap, "--gap", gap,
                            "--rates", str(rates), "--w1-m-file", str(m_file), "--policy", policy, "--mode", "full", "--allow-is", "--out", str(out)])
        assert code == 0
        state = root / "_runner" / "state" / f"{name}.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({"status": "done"}), encoding="utf-8")
    return {"root": root, "registry": reg_path, "base": base, "rates": rates}


def params(wave: dict[str, Path], **kw: object) -> e2.ParamsV2:
    return e2.ParamsV2(n_boot=200, seed_salt="t", rates_path=str(wave["rates"]), **kw)  # type: ignore[arg-type]


def test_every_job_is_usable_and_every_trial_has_ten_gates(wave: dict[str, Path]) -> None:
    res = e2.evaluate(wave["root"], wave["registry"], params(wave))
    assert res["incomplete"] is False and res["schema"] == "is_evaluation_v2/1" and res["parameters"]["n_trials_dsr"] == 96
    assert [j["failures"] for j in res["jobs"].values() if j["failures"]] == []
    assert len(res["jobs"]) == 17 and all(j["usable"] for j in res["jobs"].values())
    assert res["trial_ids"] == sorted(TRIALS)
    for t in TRIALS:
        entry = res["trials"][t]
        assert list(entry["gates"]) == list(e2.GATES_V2)
        assert entry["gates"]["G0"]["passed"] is True
        assert entry["gates"]["G1"]["passed"] is False and entry["first_failed"] == "G1" and entry["label"] == "INSUFFICIENT SAMPLE"
        g9 = entry["gates"]["G9"]["value"]["acceptance"]
        assert g9["entries"] == entry["summary"]["n_trades"] and g9["unexplained"] is False
    assert res["wave"]["finalists"] == [] and res["wave"]["candidates"] == []
    for t in TRIALS:  # P3 is a veto column only: read by G6, not by G9
        assert "p3" not in res["trials"][t]["gates"]["G9"]["value"]
        g6 = res["trials"][t]["gates"]["G6"]["value"]
        assert g6 is None or g6["p3"] is not None


def test_report_lists_every_trial_including_rejected_ones_with_fact_columns(wave: dict[str, Path]) -> None:
    res = e2.evaluate(wave["root"], wave["registry"], params(wave))
    md = e2.render_markdown(res)
    for t in TRIALS:
        assert md.count(f"| {t} |") >= 2
    assert "INSUFFICIENT SAMPLE" in md and "## 1. FACT" in md and "G9" in md and "INCOMPLETE" not in md
    head = next(line for line in md.splitlines() if line.startswith("| trial | savdolar"))
    assert all(g in head for g in e2.GATES_V2)


def test_evaluation_is_deterministic_and_the_script_writes_both_files(wave: dict[str, Path], tmp_path: Path) -> None:
    a = e2.canonical_json(e2.evaluate(wave["root"], wave["registry"], params(wave)))
    assert a == e2.canonical_json(e2.evaluate(wave["root"], wave["registry"], params(wave)))
    code = cli.main(["evaluate", "--root", str(wave["root"]), "--registry", str(wave["registry"]), "--out", str(tmp_path / "out"),
                     "--n-boot", "200", "--seed-salt", "t", "--rates", str(wave["rates"])])
    assert code == 0
    assert (tmp_path / "out" / "evaluation.json").read_text(encoding="utf-8") == a
    assert (tmp_path / "out" / "evaluation.md").read_text(encoding="utf-8").startswith("# IS 2-to'lqin")


def test_a_tampered_trade_list_fails_g0_and_stays_in_the_report(wave: dict[str, Path], tmp_path: Path) -> None:
    root = tmp_path / "results"
    shutil.copytree(wave["root"], root)
    victim = "F1-EURUSD-tp2.reference." + ACC
    meta_path = root / "res" / f"{victim}.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    trades_path = root / "res" / meta["log_files"]["trades"]["file"]
    with gzip.open(trades_path, "rt", encoding="ascii") as fh:
        lines = fh.read().rstrip("\n").split("\n")
    cells = lines[0].split(",")
    cells[17] = "123456.000000"  # net_usd of the first trade
    lines[0] = ",".join(cells)
    with gzip.open(trades_path, "wt", encoding="ascii", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    res = e2.evaluate(root, wave["registry"], params(wave))
    job = res["jobs"][victim]
    assert job["usable"] is False and any("sha256" in f or "trade list" in f for f in job["failures"])
    entry = res["trials"]["F1-EURUSD-tp2"]
    assert entry["gates"]["G0"]["passed"] is False and entry["first_failed"] == "G0" and entry["label"] == "UNEXPLAINED"
    assert "F1-EURUSD-tp2" in e2.render_markdown(res)


def test_a_missing_job_refuses_the_set_unless_incomplete_is_allowed(wave: dict[str, Path], tmp_path: Path) -> None:
    root = tmp_path / "results"
    shutil.copytree(wave["root"], root)
    (root / "res" / "F1-EURUSD-tp1.reference.SS06A.W1.G90.P3.json").unlink()
    with pytest.raises(ev.IncompleteResultSet):
        e2.evaluate(root, wave["registry"], params(wave))
    assert cli.main(["evaluate", "--root", str(root), "--registry", str(wave["registry"]), "--out", str(tmp_path / "o"), "--n-boot", "200",
                     "--rates", str(wave["rates"])]) == 2
    res = e2.evaluate(root, wave["registry"], params(wave, allow_incomplete=True))
    assert res["incomplete"] is True and res["trials"]["F1-EURUSD-tp1"]["gates"]["G0"]["passed"] is False
    assert e2.render_markdown(res).startswith("INCOMPLETE")


def test_a_run_that_does_not_end_with_the_window_or_uses_another_registry_is_a_g0_failure(wave: dict[str, Path], tmp_path: Path) -> None:
    reg = json.loads(wave["registry"].read_text(encoding="utf-8"))
    reg["windows"]["is"] = "2017-04..2017-06"
    other = tmp_path / "other.json"
    other.write_text(json.dumps(reg), encoding="utf-8")
    res = e2.evaluate(wave["root"], other, params(wave))
    fails = res["jobs"]["F1-EURUSD-tp1.reference." + ACC]["failures"]
    assert any("registry_sha256" in f for f in fails) and any("window needs warm-up" in f for f in fails)


def test_runner_state_is_required_unless_switched_off(wave: dict[str, Path], tmp_path: Path) -> None:
    root = tmp_path / "results"
    shutil.copytree(wave["root"], root)
    shutil.rmtree(root / "_runner")
    res = e2.evaluate(root, wave["registry"], params(wave))
    assert all("no readable runner state file" in j["failures"] for j in res["jobs"].values())
    off = e2.evaluate(root, wave["registry"], params(wave, require_runner_state=False))
    assert all(j["usable"] for j in off["jobs"].values())


def test_the_default_view_is_s2_w1_g90_and_the_old_one_is_a_diagnostic_preset() -> None:
    p = e2.ParamsV2()
    assert (p.accept_cost, p.accept_swap, p.accept_gap, p.g3_cost) == ("SS06A", "W1", "G90", "SS06B")
    v = e2.views_v2(p)
    assert v["acceptance"].label() == "reference.SS06A.W1.G90" and v["ss06b"].label() == "reference.SS06B.W1.G90"
    assert v["p2"].label() == "reference.SS06A.W1.G90.P2" and v["p3"].label() == "reference.SS06A.W1.G90.P3"
    legacy = e2.views_v2(e2.ParamsV2.preset("legacy"))
    assert legacy["acceptance"].label() == "reference.SS06A.SWAPCUR" and legacy["p3"].label() == "reference.SS06A.SWAPCUR.P3"
    assert e2._view_note(p).startswith("S2 (SS06A) + W1 + G90") and e2._view_note(e2.ParamsV2.preset("legacy")).startswith("DIAGNOSTIC")


@pytest.mark.parametrize("flagged", ["acceptance", "ss06b", "p2"])
def test_g9_is_independent_in_the_acceptance_g3_and_g6_views(flagged: str) -> None:
    views = {"acceptance": _job("acc", 100, 2), "ss06b": _job("alt", 100, 2), "p2": _job("p2", 100, 2), "p3": _job("p3", 100, 3)}
    views[flagged] = _job(flagged, 100, 3)  # 3/100 in exactly one view
    gate = e2.gate_g9(views)
    assert gate["passed"] is False and "UNEXPLAINED" in gate["note"]
    value = gate["value"]
    assert {k: v["unexplained"] for k, v in value.items()} == {k: (k == flagged) for k in ("acceptance", "ss06b", "p2")}
    assert "p3" not in value  # a 3/100 share in the P3 view alone never makes G9 fail (checked above: the other views stay OK)


def test_a_w1_job_needs_the_rate_table_and_its_hash(wave: dict[str, Path], tmp_path: Path) -> None:
    res = e2.evaluate(wave["root"], wave["registry"], e2.ParamsV2(n_boot=200, seed_salt="t"))
    fails = res["jobs"]["F1-EURUSD-tp1.reference." + ACC]["failures"]
    assert any("policy-rate table (--rates)" in f for f in fails)
    other = tmp_path / "other_rates.csv"
    other.write_text(Path(wave["rates"]).read_text(encoding="utf-8") + "FED,2017-06-14,2017-06-15,1.00,1.25,,synthetic\n", encoding="utf-8")
    res = e2.evaluate(wave["root"], wave["registry"], e2.ParamsV2(n_boot=200, seed_salt="t", rates_path=str(other)))
    assert any("rates_sha256" in f for f in res["jobs"]["F1-EURUSD-tp1.reference." + ACC]["failures"])


def test_provenance_hashes_and_the_view_are_in_the_result(wave: dict[str, Path]) -> None:
    res = e2.evaluate(wave["root"], wave["registry"], params(wave))
    job = res["jobs"]["F1-EURUSD-tp1.reference." + ACC]
    prov = job["provenance"]
    assert job["view"]["gap"] == "G90" and prov["w1"]["rates_sha256"] == res["parameters"]["views"]["rates_sha256"]
    assert len(prov["catalog_sha256"]) == 64 and prov["code_sha256"]["vektorix/backtest/gap_stress.py"] and prov["gap_stress"]["view"] == "G90"
    assert prov["gap_stress"]["closures_found"] > 0 and prov["w1"]["m"] == {"EURUSD": 0.01}
    assert res["parameters"]["views"]["accept_swap"] == "W1" and res["parameters"]["cost_view_note"].startswith("S2 (SS06A) + W1 + G90")
    assert "W1 swapi ssenariy" in e2.render_markdown(res)


def test_equity_tolerance_covers_the_six_decimal_log_drift_but_not_a_real_defect() -> None:
    """D-119 (prereg-v3.1): the W1 run F4-GBPUSD-N10 V2S1.W1.G90 drifted 1.1e-5 USD over 289 trades by 6-decimal rounding."""
    from vektorix.backtest import evaluation_v2 as e2
    assert e2.equity_tolerance(0) == 1e-5
    assert e2.equity_tolerance(289) > 1.1e-5  # the observed artefact passes
    assert e2.equity_tolerance(289) < 1e-3  # a one-cent error in a single trade still fails
    assert e2.equity_tolerance(1200) < 0.01
    assert e2.equity_tolerance(-5) == 1e-5


def _shift_stored_equity(root: Path, victim: str, delta: float) -> int:
    """Add ``delta`` USD to the stored equity of the last day of one job, keep the 6-decimal format and re-seal the file's row hash
    (the equity file is not part of the combined decision-log hash), so only the G0 equity comparison can catch it. Returns n_trades."""
    meta_path = root / "res" / f"{victim}.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    entry = meta["log_files"]["equity"]
    path = root / "res" / entry["file"]
    with gzip.open(path, "rt", encoding="ascii") as fh:
        lines = fh.read().rstrip("\n").split("\n")
    cells = lines[-1].split(",")
    cells[4] = f"{float(cells[4]) + delta:.6f}"
    lines[-1] = ",".join(cells)
    with gzip.open(path, "wt", encoding="ascii", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    entry["sha256_of_rows"] = ft.rows_sha256(lines)
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    return int(meta["n_trades"]) if "n_trades" in meta else -1


@pytest.mark.parametrize(("delta", "usable"), [(1.1e-5, True), (0.01, False)])
def test_g0_equity_check_end_to_end_passes_log_rounding_drift_and_catches_one_cent(wave: dict[str, Path], tmp_path: Path, delta: float,
                                                                                usable: bool) -> None:
    """D-119 audit follow-up: through load_job_v2, a drift of 1.1e-5 USD (above the v3 limit 1e-5, inside 1e-5 + 1e-6 x n for n >= 2)
    is accepted, while one cent on one day is a G0 failure."""
    root = tmp_path / "results"
    shutil.copytree(wave["root"], root)
    victim = "F1-EURUSD-tp2.reference." + ACC
    base = e2.evaluate(wave["root"], wave["registry"], params(wave))
    n = base["trials"]["F1-EURUSD-tp2"]["summary"]["n_trades"]
    assert n >= 2  # the scenario must have enough trades for the per-trade part of the tolerance to matter
    _shift_stored_equity(root, victim, delta)
    job = e2.evaluate(root, wave["registry"], params(wave))["jobs"][victim]
    assert job["usable"] is usable
    assert any("daily equity" in f for f in job["failures"]) is (not usable)
