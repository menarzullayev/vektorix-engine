"""D-114 (PREFREEZE_AUDIT) on the wave-2 evaluation: one wave one set of inputs, gap coverage, inertness, DSR N, mutants, report text.

The fixture is the synthetic wave of ``test_evaluation_v2`` (F1 on EURUSD and F4 on GBPUSD with a 30-hour market closure in the middle of a
week: a real W1 swap, a real G90 shift and a G90P permanent charge). No real data, no ``--allow-is`` on real months.
"""

from __future__ import annotations

import gzip
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.unit.test_evaluation_v2 import ACC, TRIALS, cli, params, wave  # noqa: F401  (``wave`` is a fixture)
from vektorix.backtest import evaluation as ev
from vektorix.backtest import evaluation_v2 as e2


def _meta(root: Path, name: str) -> tuple[Path, dict[str, Any]]:
    path = root / "res" / f"{name}.json"
    return path, json.loads(path.read_text(encoding="utf-8"))


def _copy(wave: dict[str, Path], tmp_path: Path) -> Path:  # noqa: F811
    root = tmp_path / "results"
    shutil.copytree(wave["root"], root)
    return root


def _tamper(root: Path, name: str, fn: Any) -> None:
    path, meta = _meta(root, name)
    fn(meta)
    path.write_text(json.dumps(meta, indent=1), encoding="utf-8")


F1 = "F1-EURUSD-tp2.reference." + ACC
F1_TP1 = "F1-EURUSD-tp1.reference." + ACC
F4 = "F4-GBPUSD-N10.reference." + ACC
G90P = "F4-GBPUSD-N10.reference.SS06A.W1.G90P"


# ---------------------------------------------------------------------------------------------------------------- one wave, one set of inputs


@pytest.mark.parametrize(("label", "mutate", "needle"), [
    ("m file hash", lambda m: m["w1"]["m_source"].__setitem__("sha256", "0" * 64), "m_sha256"),
    ("catalogue hash", lambda m: m.__setitem__("catalog_sha256", "1" * 64), "catalog_sha256"),
    ("dataset manifest", lambda m: m["dataset_manifest"].__setitem__("sha256", "2" * 64), "dataset_manifest_sha256"),
    ("git commit", lambda m: m["ledger"].__setitem__("git_commit", "3" * 40), "git_commit"),
    ("one code file", lambda m: m["ledger"]["code_sha256"].__setitem__("vektorix/backtest/gap_stress.py", "4" * 64), "code_sha256"),
    ("environment", lambda m: m["ledger"]["environment"].__setitem__("pip_freeze_sha256", "5" * 64), "pip_freeze_sha256"),
    ("rate table", lambda m: m["w1"].__setitem__("rates_sha256", "6" * 64), "rates_sha256"),
    ("m value", lambda m: m["w1"]["m"].__setitem__("EURUSD", 0.02), "m_value:EURUSD"),
])
def test_a_job_that_differs_from_the_rest_of_the_wave_makes_its_trial_unexplained(wave: dict[str, Path], tmp_path: Path, label: str, mutate: Any,  # noqa: F811
                                                                                  needle: str) -> None:
    root = _copy(wave, tmp_path)
    _tamper(root, F1, mutate)
    res = e2.evaluate(root, wave["registry"], params(wave))
    fails = res["jobs"][F1]["failures"]
    assert any(needle in f and "differs from the wave" in f for f in fails), (label, fails)
    entry = res["trials"]["F1-EURUSD-tp2"]
    assert entry["gates"]["G0"]["passed"] is False and entry["first_failed"] == "G0" and entry["label"] == "UNEXPLAINED"
    assert any(needle in f for f in entry["gates"]["G0"]["value"])  # the reason is in the G0 value, named
    assert all(res["trials"][t]["gates"]["G0"]["passed"] is True for t in TRIALS if t != "F1-EURUSD-tp2")  # one deviating job does not taint the rest
    assert any(d["job"] == F1 for d in res["wave"]["consistency"]["deviations"])


@pytest.mark.parametrize("path", [("catalog_sha256",), ("dataset_manifest",), ("ledger", "git_commit"), ("ledger", "code_sha256"), ("ledger", "environment"),
                                  ("w1", "rates_sha256")])
def test_a_provenance_field_that_is_missing_is_a_g0_failure(wave: dict[str, Path], tmp_path: Path, path: tuple[str, ...]) -> None:  # noqa: F811
    root = _copy(wave, tmp_path)

    def drop(meta: dict[str, Any]) -> None:
        node = meta
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = None

    _tamper(root, F1, drop)
    res = e2.evaluate(root, wave["registry"], params(wave))
    fails = res["jobs"][F1]["failures"]
    assert any(f.startswith("provenance:") and "missing" in f for f in fails), fails
    assert res["trials"]["F1-EURUSD-tp2"]["label"] == "UNEXPLAINED"


def test_pinned_values_override_the_majority(wave: dict[str, Path]) -> None:  # noqa: F811
    ref = e2.evaluate(wave["root"], wave["registry"], params(wave))["wave"]["consistency"]["reference"]
    ok = e2.evaluate(wave["root"], wave["registry"], params(wave, expect={"catalog_sha256": ref["catalog_sha256"]}))
    assert ok["trials"]["F1-EURUSD-tp1"]["gates"]["G0"]["passed"] is True
    res = e2.evaluate(wave["root"], wave["registry"], params(wave, expect={"catalog_sha256": "0" * 64, "git_commit": ref["git_commit"]}))
    assert all(res["trials"][t]["label"] == "UNEXPLAINED" for t in TRIALS)
    assert all(any("(pinned)" in f for f in j["failures"]) for j in res["jobs"].values())


def test_require_final_m_refuses_a_plain_or_preliminary_m_file(wave: dict[str, Path]) -> None:  # noqa: F811
    res = e2.evaluate(wave["root"], wave["registry"], params(wave, require_final_m=True))
    assert all(any("FINAL is required" in f for f in j["failures"]) for j in res["jobs"].values())
    assert res["trials"]["F1-EURUSD-tp1"]["label"] == "UNEXPLAINED"
    assert e2.evaluate(wave["root"], wave["registry"], params(wave))["trials"]["F1-EURUSD-tp1"]["gates"]["G0"]["passed"] is True  # off by default


def _fake_job(name: str, fp: dict[str, Any], w1: dict[str, Any] | None = None) -> e2.JobResultV2:
    job = e2.JobResultV2(name, "T", ev.View(), [])
    job.extra = {"fingerprint": fp, "w1": w1}
    return job


BASE_FP: dict[str, Any] = {"catalog_sha256": "c", "dataset_manifest_sha256": "d", "git_commit": "g", "git_dirty": False, "code_sha256": "k",
                           "python": "3.12.1", "numpy": "2.5", "nautilus_trader": None, "pip_freeze_sha256": "p"}


def test_consistency_unit_majority_pin_missing_and_optional_fields() -> None:
    jobs = {n: _fake_job(n, dict(BASE_FP)) for n in "abc"}
    jobs["x"] = _fake_job("x", {**BASE_FP, "catalog_sha256": "OTHER"})
    out = e2.check_wave_consistency(jobs, e2.ParamsV2())
    assert [d["job"] for d in out["deviations"]] == ["x"] and jobs["x"].failures and not jobs["a"].failures
    assert out["reference"]["catalog_sha256"] == "c"
    pinned = {n: _fake_job(n, dict(BASE_FP)) for n in "ab"}
    e2.check_wave_consistency(pinned, e2.ParamsV2(expect={"git_commit": "wanted"}))
    assert all("(pinned)" in j.failures[0] for j in pinned.values())
    optional = {"a": _fake_job("a", {**BASE_FP, "nautilus_trader": None, "git_dirty": None})}  # no NautilusTrader / no git: allowed
    e2.check_wave_consistency(optional, e2.ParamsV2())
    assert not optional["a"].failures
    required = {"a": _fake_job("a", {**BASE_FP, "python": None})}
    e2.check_wave_consistency(required, e2.ParamsV2())
    assert required["a"].failures == ["provenance: python is missing in the result file"]
    pinned_opt = {"a": _fake_job("a", {**BASE_FP, "git_dirty": None})}
    e2.check_wave_consistency(pinned_opt, e2.ParamsV2(expect={"git_dirty": False}))
    assert pinned_opt["a"].failures  # an optional field that is PINNED must be present


def test_consistency_unit_command_line_m_cannot_be_pinned_and_final_status_is_required() -> None:
    fp = {**BASE_FP, "rates_sha256": "r", "m_sha256": None, "m_status": "FINAL", "m_value:EURUSD": 0.01}
    job = _fake_job("a", fp, {"m_source": {"command_line": True}})
    e2.check_wave_consistency({"a": job}, e2.ParamsV2())
    assert any("command line" in f for f in job.failures) and any("m_sha256" in f for f in job.failures)
    ok = _fake_job("b", {**fp, "m_sha256": "h", "m_status": "FINAL"}, {"m_source": {}})
    e2.check_wave_consistency({"b": ok}, e2.ParamsV2(require_final_m=True))
    assert not ok.failures
    prelim = _fake_job("c", {**fp, "m_sha256": "h", "m_status": "PRELIMINARY_NOT_FINAL"}, {"m_source": {}})
    e2.check_wave_consistency({"c": prelim}, e2.ParamsV2(require_final_m=True))
    assert any("FINAL is required" in f for f in prelim.failures)
    plain = _fake_job("d", {**fp, "m_sha256": "h", "m_status": None}, {"m_source": {}})
    e2.check_wave_consistency({"d": plain}, e2.ParamsV2())  # a status is optional unless FINAL is demanded
    assert not plain.failures
    e2.check_wave_consistency({"d": plain}, e2.ParamsV2(require_final_m=True))
    assert any("FINAL is required" in f for f in plain.failures)


# ---------------------------------------------------------------------------------------------------------------- DSR N


def test_dsr_n_is_the_registry_value_never_below_the_registered_trials(wave: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    res = e2.evaluate(wave["root"], wave["registry"], params(wave))
    assert res["parameters"]["n_trials_dsr"] == 96 == res["parameters"]["n_trials_registry"] and "this wave only" in res["wave"]["dsr_n_note"]
    assert e2.evaluate(wave["root"], wave["registry"], params(wave, n_trials=120))["parameters"]["n_trials_dsr"] == 120
    for bad in (0, -1, 3):
        with pytest.raises(ValueError, match="below the 4 registered trials"):
            e2.evaluate(wave["root"], wave["registry"], params(wave, n_trials=bad))
    no_n = tmp_path / "registry_no_n.json"
    raw = json.loads(wave["registry"].read_text(encoding="utf-8"))
    del raw["dsr_n_total"]
    no_n.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="DSR N is not set"):
        e2.evaluate(wave["root"], no_n, params(wave))
    argv = ["evaluate", "--root", str(wave["root"]), "--registry", str(wave["registry"]), "--out", str(tmp_path / "o"), "--rates", str(wave["rates"])]
    assert cli.main([*argv, "--n-trials", "0"]) == 2 and not (tmp_path / "o").exists()  # refused, nothing written
    assert cli.main([*argv, "--n-trials", "3"]) == 2


def test_the_full_registry_gives_n_96_and_refuses_35(tmp_path: Path) -> None:
    from vektorix.backtest import family_trials as ft

    path = tmp_path / "r.json"
    path.write_text(json.dumps(ft.build_registry()), encoding="utf-8")
    reg = e2.load_registry_v3(path)
    assert e2.resolve_n_trials(e2.ParamsV2(), reg) == 96 and e2.resolve_n_trials(e2.ParamsV2(n_trials=96), reg) == 96
    with pytest.raises(ValueError, match="below the 36"):
        e2.resolve_n_trials(e2.ParamsV2(n_trials=35), reg)


# ---------------------------------------------------------------------------------------------------------------- gap coverage, inertness, mutants


def test_silently_lost_closures_and_too_many_edge_closures_are_g0_failures(wave: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    root = _copy(wave, tmp_path)
    _tamper(root, F1, lambda m: m["gap_stress"].__setitem__("closures_missing", 1))
    _tamper(root, F1_TP1, lambda m: m["gap_stress"].__setitem__("closures_at_data_edge", 3))
    res = e2.evaluate(root, wave["registry"], params(wave))
    assert any("silently not stressed" in f for f in res["jobs"][F1]["failures"])
    assert any("at the data edge, at most 2" in f for f in res["jobs"][F1_TP1]["failures"])
    clean = e2.evaluate(wave["root"], wave["registry"], params(wave))
    assert not any("gap stress" in f for j in clean["jobs"].values() for f in j["failures"])  # the benign closures at the data edge are not an error


def test_the_f4_job_carries_real_swap_and_gap_effects_and_they_are_in_the_report(wave: dict[str, Path]) -> None:  # noqa: F811
    res = e2.evaluate(wave["root"], wave["registry"], params(wave))
    i = res["trials"]["F4-GBPUSD-N10"]["inertness"]
    assert i["trades_across_rollover"] > 0 and i["w1_swap_sum_usd"] != 0.0 and i["ticks_shifted"] > 0
    assert i["positions_across_closure"] >= 1 and i["positions_with_s_gt_0"] >= 1 and i["gap_open_entries_blocked"] == 0
    x = res["trials"]["F4-GBPUSD-N10"]["extra_loss_vs_gh"]
    assert x["method"] == "rerun_gh" and isinstance(x["usd"], float)  # a position was touched: the GH run was repeated
    f1 = res["trials"]["F1-EURUSD-tp1"]
    assert f1["inertness"]["trades_across_rollover"] == 0 and f1["inertness"]["w1_swap_sum_usd"] == 0.0 and f1["extra_loss_vs_gh"]["usd"] == 0.0
    assert f1["extra_loss_vs_gh"]["method"] == "identical_logs"  # F1 closes the same day: W1 and G90 are inert, and the report says so
    md = e2.render_markdown(res)
    assert "## 3a. FACT: inertlik" in md and "rollover kesganlar" in md
    section = md.split("## 3a.")[1].split("## 4.")[0]
    row = next(line for line in section.splitlines() if line.startswith("| F4-GBPUSD-N10 |"))
    assert f"| {i['trades_across_rollover']} |" in row


def test_the_permanent_shift_view_books_a_charge_that_reconciles_and_is_report_only(wave: dict[str, Path]) -> None:  # noqa: F811
    res = e2.evaluate(wave["root"], wave["registry"], params(wave))
    job, base = res["jobs"][G90P], res["jobs"][F4]
    assert job["usable"] and job["reconciliation"]["ok"] and job["view"]["gap"] == "G90P"
    gp = json.loads((wave["root"] / "res" / f"{G90P}.json").read_text(encoding="utf-8"))["gap_permanent"]
    assert gp["charges"] >= 1 and gp["usd_total"] > 0
    assert job["metrics"]["net_profit_usd"] == pytest.approx(base["metrics"]["net_profit_usd"] - gp["usd_total"], abs=1e-3)  # the charge, nothing else
    assert G90P not in {res["trials"]["F4-GBPUSD-N10"]["jobs"][k] for k in ("acceptance", "ss06b", "p2")}  # not a gate view


def test_a_tampered_permanent_charge_file_fails_the_check(wave: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    root = _copy(wave, tmp_path)
    _, meta = _meta(root, G90P)
    f = root / "res" / meta["log_files"]["gapperm"]["file"]
    with gzip.open(f, "rt", encoding="ascii") as fh:
        rows = fh.read().rstrip("\n").split("\n")
    c = rows[0].split(",")
    c[5] = "0.000001"
    rows[0] = ",".join(c)
    with gzip.open(f, "wt", encoding="ascii", newline="\n") as fh:
        fh.write("\n".join(rows) + "\n")
    res = e2.evaluate(root, wave["registry"], params(wave))
    assert res["jobs"][G90P]["usable"] is False and any("gapperm" in x or "sha256" in x for x in res["jobs"][G90P]["failures"])


def test_a_p_view_without_its_charge_file_is_refused(wave: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    root = _copy(wave, tmp_path)
    _tamper(root, G90P, lambda m: m["log_files"].pop("gapperm"))
    res = e2.evaluate(root, wave["registry"], params(wave))
    assert any("without its gapperm charges file" in f for f in res["jobs"][G90P]["failures"])


def test_mutants_n13_n14_the_trade_from_and_window_checks_bite(wave: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    root = _copy(wave, tmp_path)
    _tamper(root, F1, lambda m: m.__setitem__("trade_from", "2017-03"))
    _tamper(root, F1_TP1, lambda m: m.__setitem__("window", "tierb"))
    res = e2.evaluate(root, wave["registry"], params(wave))
    assert any("trade_from is '2017-03'" in f for f in res["jobs"][F1]["failures"])
    assert any("window is 'tierb'" in f for f in res["jobs"][F1_TP1]["failures"])


def test_mutant_n15_the_g0_recomputation_uses_the_m_of_the_result_file(wave: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    root = _copy(wave, tmp_path)
    _tamper(root, F4, lambda m: m["w1"]["m"].__setitem__("GBPUSD", 0.0))  # the file claims m = 0; its swaps were booked with 0.012
    res = e2.evaluate(root, wave["registry"], params(wave))
    assert any("reconciliation failed" in f for f in res["jobs"][F4]["failures"]) and res["jobs"][F4]["usable"] is False
    assert res["trials"]["F4-GBPUSD-N10"]["label"] == "UNEXPLAINED"


def test_inertness_counters_are_checked_against_the_cost_rows(wave: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    root = _copy(wave, tmp_path)
    _tamper(root, F4, lambda m: m["inertness"].__setitem__("trades_across_rollover", 0))
    _tamper(root, F1, lambda m: m.pop("inertness"))
    res = e2.evaluate(root, wave["registry"], params(wave))
    assert any("inertness trades_across_rollover" in f for f in res["jobs"][F4]["failures"])
    assert any("no inertness counters" in f for f in res["jobs"][F1]["failures"])


def test_a_gap_view_of_a_full_run_needs_the_extra_loss(wave: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    root = _copy(wave, tmp_path)
    _tamper(root, F1, lambda m: m.pop("extra_loss_vs_gh"))
    res = e2.evaluate(root, wave["registry"], params(wave))
    assert any("without extra_loss_vs_gh" in f for f in res["jobs"][F1]["failures"])


def test_the_g3_note_names_the_g3_view_of_wave_2(wave: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    root = _copy(wave, tmp_path)
    for f in (root / "res").glob("F1-EURUSD-tp1.reference.SS06B.W1.G90.*"):
        f.unlink()
    res = e2.evaluate(root, wave["registry"], params(wave, allow_incomplete=True))
    assert res["trials"]["F1-EURUSD-tp1"]["gates"]["G3"]["note"] == "no usable result in the G3 view (reference.SS06B.W1.G90)"


# ---------------------------------------------------------------------------------------------------------------- report text


def test_the_report_states_g3_g6_the_dsr_source_and_warns_when_s2_stands_alone(wave: dict[str, Path]) -> None:  # noqa: F811
    md = e2.render_markdown(e2.evaluate(wave["root"], wave["registry"], params(wave)))
    assert "G3 = reference.SS06B.W1.G90 (P0)" in md and "G6 = reference.SS06A.W1.G90.P2" in md and "P3 veto = reference.SS06A.W1.G90.P3" in md
    assert "this wave only" in md and "N = 96" in md
    assert "## 5a. FACT: sezgirlik (FAQAT HISOBOT" in md and "OGOHLANTIRISH" in md and "S2 yolg'iz ko'rsatilmasligi sharti" in md
    assert "## 7a." in md and "Hech bir ishda xato yo'q." in md  # a clean wave: no deviation, no failure


def test_the_sensitivity_tables_show_s0_s1_s2_with_w0_w1_w2_and_no_warning_when_complete() -> None:
    p = {"engine": "reference", "views": {"accept_gap": "G90", "accept_cost": "SS06A", "accept_swap": "W1"}}
    jobs: dict[str, Any] = {}
    for c in e2.SENSITIVITY_COSTS:
        for w in e2.SENSITIVITY_SWAPS:
            jobs[f"T.reference.{c}.{w}.G90"] = {"metrics": {"profit_factor": 1.5, "expectancy_usd": 2.0}}
    for g in e2.SENSITIVITY_GAPS:
        jobs.setdefault("T.reference.SS06A.W1" if g == "GH" else f"T.reference.SS06A.W1.{g}", {"metrics": {"profit_factor": 1.1, "expectancy_usd": 0.5}})
    text = "\n".join(e2._sensitivity_section({"jobs": jobs, "trial_ids": ["T"], "parameters": p}))
    assert "OGOHLANTIRISH" not in text and "V2S0/SWAP0" in text and "V2S1/W1" in text and "SS06A/SWAPCUR" in text and "G90P" in text
    partial = "\n".join(e2._sensitivity_section({"jobs": {"T.reference.SS06A.W1.G90": {"metrics": {"profit_factor": 1.0, "expectancy_usd": 1.0}}},
                                                 "trial_ids": ["T"], "parameters": p}))
    assert "OGOHLANTIRISH" in partial and "(1/9)" in partial
