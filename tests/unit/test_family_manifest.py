"""scripts/make_trial_registry_v3.py and scripts/make_family_manifest.py: counts, names, the allow-is rule."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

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


reg_script = _load("make_trial_registry_v3")
man = _load("make_family_manifest")


@pytest.fixture(scope="module")
def registry_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("reg") / "TRIAL_REGISTRY_v3.draft.json"
    assert reg_script.main(["--out", str(path)]) == 0
    return path


def make(registry_path: Path, tmp_path: Path, *extra: str) -> list[dict[str, object]]:
    out = tmp_path / "m.json"
    argv = ["--registry", str(registry_path), "--curated", "C", "--catalog", "G.json", "--python", "py", "--script", "family_trial_run.py",
            "--rates", "rates.csv", "--w1-m-file", "m.json", "--out", str(out), *extra]
    assert man.main(argv) == 0
    return json.loads(out.read_text(encoding="utf-8"))["jobs"]


def test_registry_script_writes_36_trials_deterministically(registry_path: Path, tmp_path: Path) -> None:
    data = json.loads(registry_path.read_text(encoding="utf-8"))
    assert data["trial_count"] == len(data["trials"]) == 36 and data["status"] == "DRAFT" and data["dsr_n_total"] == 96
    again = tmp_path / "again.json"
    reg_script.main(["--out", str(again)])
    assert again.read_bytes() == registry_path.read_bytes()
    assert len({t["id"] for t in data["trials"]}) == 36
    assert {t["spec"] for t in data["trials"]} == {"F1_F3_F4_SPEC_DRAFT v0.3", "F2_SPEC_DRAFT v0.5"}


def test_registry_default_output_is_not_in_research() -> None:
    out = reg_script.DEFAULT_OUT
    assert out.name == "TRIAL_REGISTRY_v3.draft.json" and "research" not in out.parts and out.parent.name == "reports"


def test_default_preset_is_the_preregistered_s2_w1_g90_view(registry_path: Path, tmp_path: Path) -> None:
    jobs = make(registry_path, tmp_path, "--window", "tierb")
    assert len(jobs) == 144 and len({j["name"] for j in jobs}) == 144
    assert {j["name"].split(".reference.")[1] for j in jobs} == {"SS06A.W1.G90", "SS06B.W1.G90", "SS06A.W1.G90.P2", "SS06A.W1.G90.P3"}
    p3 = [j for j in jobs if j["name"].endswith(".P3")]
    assert len(p3) == 36 and all(j["name"].split(".reference.")[1] == "SS06A.W1.G90.P3" for j in p3)  # P3: acceptance view only
    for j in jobs:
        argv = j["argv"]
        assert argv[argv.index("--swap") + 1] == "W1" and argv[argv.index("--gap") + 1] == "G90"
        assert argv[argv.index("--rates") + 1] == "rates.csv" and argv[argv.index("--w1-m-file") + 1] == "m.json"


def test_sensitivity_preset_has_every_swap_and_gap_view(registry_path: Path, tmp_path: Path) -> None:
    jobs = make(registry_path, tmp_path, "--window", "tierb", "--preset", "wave2_sensitivity")
    assert len(jobs) == 36 * 14 and len({j["name"] for j in jobs}) == 36 * 14
    names = {j["name"].split(".reference.")[1] for j in jobs}
    # S0 / S1 / S2 x W0 / W1 / W2 side by side at G90 (D-089 condition 1) ...
    assert {f"{c}.{s}.G90" for c in ("V2S0", "V2S1", "SS06A") for s in ("SWAP0", "W1", "SWAPCUR")} <= names
    # ... and the gap views of the acceptance cost view; G90P is the report-only permanent shift
    assert {"SS06A.W1", "SS06A.W1.G50", "SS06A.W1.G99", "SS06A.W1.GMAX", "SS06A.W1.G90P"} <= names
    assert not any(n.endswith((".P2", ".P3")) for n in names)  # sensitivity is P0 only
    w0 = next(j for j in jobs if j["name"].endswith(".SWAP0.G90"))
    assert "--rates" not in w0["argv"] and "--w1-m-file" not in w0["argv"]


def test_legacy_gates_preset_keeps_three_views_per_trial(registry_path: Path, tmp_path: Path) -> None:
    jobs = make(registry_path, tmp_path, "--window", "tierb", "--preset", "gates")
    assert len(jobs) == 144 and len({j["name"] for j in jobs}) == 144
    assert {j["name"].split(".reference.")[1] for j in jobs} == {"SS06A.SWAPCUR", "SS06B.SWAPCUR", "SS06A.SWAPCUR.P2", "SS06A.SWAPCUR.P3"}
    p3 = [j for j in jobs if j["name"].endswith(".P3")]
    assert len(p3) == 36 and all(j["name"].split(".reference.")[1] == "SS06A.SWAPCUR.P3" for j in p3)  # P3: acceptance view only


def test_acceptance_and_full_presets(registry_path: Path, tmp_path: Path) -> None:
    assert len(make(registry_path, tmp_path, "--window", "tierb", "--preset", "acceptance")) == 36
    full = make(registry_path, tmp_path, "--window", "tierb", "--preset", "full")
    assert len(full) == 36 * 19 and len({j["name"] for j in full}) == 36 * 19
    assert sum(1 for j in full if j["name"].endswith(".P3")) == 36


def test_explicit_views_and_trial_filter(registry_path: Path, tmp_path: Path) -> None:
    jobs = make(registry_path, tmp_path, "--window", "tierb", "--views", "V2S1:SWAP0:P0,V2S1:SWAP0:P2",
                "--trials", "F2-EURUSD-k1.0,F4-XAUUSD-N60")
    assert [j["name"] for j in jobs] == ["F2-EURUSD-k1.0.reference.V2S1.SWAP0", "F2-EURUSD-k1.0.reference.V2S1.SWAP0.P2",
                                         "F4-XAUUSD-N60.reference.V2S1.SWAP0", "F4-XAUUSD-N60.reference.V2S1.SWAP0.P2"]


def test_job_shape_and_names_match_the_evaluation_views(registry_path: Path, tmp_path: Path) -> None:
    jobs = make(registry_path, tmp_path, "--window", "tierb", "--mode", "full", "--months", "2016-07:2016-08", "--trials", "F1-GBPUSD-tpnone")
    p2 = next(j for j in jobs if j["name"].endswith(".P2"))
    assert p2["name"] == ev.job_name("F1-GBPUSD-tpnone", e2.ViewG(cost="SS06A", swap="W1", policy="P2", gap="G90"))
    legacy = make(registry_path, tmp_path, "--window", "tierb", "--preset", "gates", "--trials", "F1-GBPUSD-tpnone")
    assert next(j for j in legacy if j["name"].endswith(".P2"))["name"] == ev.job_name("F1-GBPUSD-tpnone", ev.View(cost="SS06A", swap="SWAPCUR", policy="P2"))
    argv = p2["argv"]
    assert argv[:2] == ["py", "family_trial_run.py"] and p2["outputs"] == [f"res/{p2['name']}.json"] and p2["expect_json"] is True
    flags = dict(zip(argv[2::2], argv[3::2], strict=False))
    assert flags["--trial"] == "F1-GBPUSD-tpnone" and flags["--policy"] == "P2" and flags["--mode"] == "full" and flags["--out"] == "{out0}"
    assert flags["--months"] == "2016-07:2016-08" and flags["--window"] == "tierb" and flags["--gap"] == "G90"
    assert "--allow-is" not in argv


def test_allow_is_is_only_embedded_on_request_and_only_for_the_is_window(registry_path: Path, tmp_path: Path) -> None:
    plain = make(registry_path, tmp_path, "--window", "is", "--preset", "acceptance")
    assert len(plain) == 36 and all("--allow-is" not in j["argv"] for j in plain)
    embedded = make(registry_path, tmp_path, "--window", "is", "--preset", "acceptance", "--embed-allow-is")
    assert all(j["argv"].count("--allow-is") == 1 for j in embedded)
    tier = make(registry_path, tmp_path, "--window", "tierb", "--preset", "acceptance", "--embed-allow-is")
    assert all("--allow-is" not in j["argv"] for j in tier)


@pytest.mark.parametrize("extra", [["--views", "SS06A:W1:P0:G91"], ["--views", "SS06A:SWAPCUR:P0:G90:X"], ["--views", "SS06A:SWAPCUR:P4"], ["--views", "SS06A:SWAPCUR"], ["--views", "SS06A:SWAPCUR:P0,SS06A:SWAPCUR:P0"],
                                   ["--trials", "F9-EURUSD-k1.0"]])
def test_bad_views_and_unknown_trials_are_refused(registry_path: Path, tmp_path: Path, extra: list[str]) -> None:
    argv = ["--registry", str(registry_path), "--curated", "C", "--catalog", "G.json", "--python", "py", "--script", "s.py",
            "--out", str(tmp_path / "m.json"), "--window", "tierb", *extra]
    with pytest.raises(SystemExit):
        man.main(argv)
    assert ft.POLICIES == ("P0", "P1", "P2", "P3")


def test_a_w1_view_without_the_rate_table_or_m_is_refused(registry_path: Path, tmp_path: Path) -> None:
    argv = ["--registry", str(registry_path), "--curated", "C", "--catalog", "G.json", "--python", "py", "--script", "s.py",
            "--out", str(tmp_path / "m.json"), "--window", "tierb"]
    with pytest.raises(SystemExit, match="W1"):
        man.main(argv)  # the default preset is W1
    with pytest.raises(SystemExit, match="W1"):
        man.main([*argv, "--rates", "r.csv"])
    assert man.main([*argv, "--rates", "r.csv", "--w1-m-file", "m.json"]) == 0
    assert man.main([*argv, "--preset", "gates"]) == 0  # a diagnostic preset needs neither
