"""D-114: the job lock (hard kill), atomic output, exit codes, provenance of a run, inputs that changed after the manifest was written.

Synthetic data only; ``--allow-is`` never appears.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import textwrap
import time
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.unit import _family_synth as fs
from vektorix.backtest import run_lock as rl
from vektorix.backtest import run_provenance as rp

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "family_trial_run.py"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"{name}_d114", REPO / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"{name}_d114"] = mod
    spec.loader.exec_module(mod)
    return mod


ftr = _load("family_trial_run")
man = _load("make_family_manifest")


# ---------------------------------------------------------------------------------------------------------------- the lock


HOLDER = textwrap.dedent("""
    import sys, time
    from pathlib import Path
    from vektorix.backtest.run_lock import RunLock
    lock = RunLock(Path(sys.argv[1]))
    lock.acquire()
    print("held", flush=True)
    time.sleep(120)
""")


def start_holder(lock_path: Path) -> subprocess.Popen[str]:
    proc = subprocess.Popen([sys.executable, "-c", HOLDER, str(lock_path)], stdout=subprocess.PIPE, text=True, cwd=REPO)
    assert proc.stdout is not None and proc.stdout.readline().strip() == "held"
    return proc


def test_acquire_release_and_the_lock_file_names_pid_and_start_time(tmp_path: Path) -> None:
    path = tmp_path / "job.lock"
    lock = rl.RunLock(path)
    with lock:
        info = json.loads(path.read_text(encoding="utf-8"))
        assert info["pid"] == os.getpid() and info["start"] > 0 and info["host"]
        with pytest.raises(rl.RunBusy, match="held by a running process"):
            rl.RunLock(path).acquire()  # a second copy in the same process family is refused too
    assert not path.exists()  # released


def test_a_second_copy_is_refused_while_the_first_is_alive_and_takes_over_after_a_hard_kill(tmp_path: Path) -> None:
    path = tmp_path / "res" / "job.lock"
    holder = start_holder(path)
    try:
        with pytest.raises(rl.RunBusy):
            rl.RunLock(path).acquire()
        holder.kill()  # TerminateProcess / SIGKILL: no finally, no atexit, the lock file stays behind
        holder.wait(timeout=30)
        assert path.exists()
        (tmp_path / "res" / "job.events.csv.gz.tmp4242").write_text("partial", encoding="utf-8")
        lock = rl.RunLock(path)
        lock.acquire()
        assert lock.took_over_stale is True and json.loads(path.read_text(encoding="utf-8"))["pid"] == os.getpid()
        assert rl.remove_leftovers(tmp_path / "res" / "job") == ["job.events.csv.gz.tmp4242"]
        lock.release()
        assert not path.exists()
    finally:
        if holder.poll() is None:
            holder.kill()


def test_a_reused_pid_with_another_start_time_is_a_stale_lock(tmp_path: Path) -> None:
    path = tmp_path / "job.lock"
    path.write_text(json.dumps({"pid": os.getpid(), "start": 1.0, "host": "x"}), encoding="utf-8")  # our own pid, but "started in 1970"
    lock = rl.RunLock(path)
    lock.acquire()
    assert lock.took_over_stale is True
    lock.release()


def test_an_unreadable_lock_is_stale_and_a_foreign_lock_is_not_removed_by_release(tmp_path: Path) -> None:
    path = tmp_path / "job.lock"
    path.write_text("not json", encoding="utf-8")
    lock = rl.RunLock(path)
    lock.acquire()
    assert lock.took_over_stale is True
    path.write_text(json.dumps({"pid": os.getpid() + 7, "start": 0.0}), encoding="utf-8")  # somebody else owns it now
    lock.release()
    assert path.exists()  # not ours any more: left alone


def test_process_start_time_of_a_dead_pid_is_none_and_of_ours_is_stable() -> None:
    a, b = rl.process_start_time(os.getpid()), rl.process_start_time(os.getpid())
    assert a is not None and a == b
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait(timeout=30)
    time.sleep(0.1)
    assert rl.process_start_time(proc.pid) is None


# ---------------------------------------------------------------------------------------------------------------- the job script


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("curated_d114")
    sc = fs.scenario("F1", date(2016, 7, 4))
    first, last = fs.write_curated(root, "EURUSD", sc.ts, sc.bid, sc.ask, 5)
    catalog = fs.write_catalog(root / "catalog.json", sc.ts)
    return {"root": root, "months": f"{first}:{last}", "catalog": catalog, "rates": fs.write_rates(root / "rates.csv")}


def argv(d: dict[str, Any], out: Path, *extra: str) -> list[str]:
    return ["--curated", str(d["root"]), "--catalog", str(d["catalog"]), "--window", "tierb", "--months", str(d["months"]), "--family", "F1",
            "--symbol", "EURUSD", "--variant", "1", "--cost", "SS06A", "--swap", "SWAPCUR", "--out", str(out), *extra]


def run_script(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=REPO, timeout=300, check=False)


def test_a_second_copy_exits_75_and_writes_nothing_while_the_first_is_alive(tmp_path: Path, data: dict[str, Any]) -> None:
    out = tmp_path / "res" / "job.json"
    holder = start_holder(out.with_suffix(".lock"))
    try:
        res = run_script(argv(data, out))
        assert res.returncode == 75 and "BUSY" in res.stderr
        assert not out.exists() and sorted(p.name for p in out.parent.iterdir()) == ["job.lock"]  # not a byte of output, the other owner's lock intact
    finally:
        holder.kill()
        holder.wait(timeout=30)


def test_after_a_hard_kill_the_rerun_takes_over_cleans_the_partial_files_and_completes(tmp_path: Path, data: dict[str, Any]) -> None:
    out = tmp_path / "res" / "job.json"
    holder = start_holder(out.with_suffix(".lock"))
    holder.kill()
    holder.wait(timeout=30)
    (tmp_path / "res" / "job.events.csv.gz.tmp999").write_text("half a file", encoding="utf-8")
    (tmp_path / "res" / "job.json.tmp999").write_text("{", encoding="utf-8")
    res = run_script(argv(data, out, "--mode", "full"))
    assert res.returncode == 0, res.stderr
    names = sorted(p.name for p in out.parent.iterdir())
    assert not any("tmp" in n or n.endswith(".lock") for n in names)  # leftovers gone, lock released
    assert {"job.json", "job.events.csv.gz", "job.trades.csv.gz", "job.equity.csv.gz", "job.days.csv.gz", "job.costs.csv.gz"} <= set(names)
    assert json.loads(out.read_text(encoding="utf-8"))["error"] is None


def test_the_json_is_the_completion_marker_and_a_failed_write_leaves_no_final_file(tmp_path: Path, data: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    out = tmp_path / "res" / "job.json"
    real = os.replace

    def fail_on_trades(src: Any, dst: Any) -> None:
        if str(dst).endswith(".trades.csv.gz"):
            raise OSError("disk full (simulated)")
        real(src, dst)

    monkeypatch.setattr(ftr.os, "replace", fail_on_trades)
    assert ftr.main(argv(data, out, "--mode", "full")) == 1  # the run stores its error ...
    meta = json.loads(out.read_text(encoding="utf-8"))
    assert "disk full" in meta["error"] and "log_files" not in meta  # ... and does not claim files it did not write
    assert not (tmp_path / "res" / "job.trades.csv.gz").exists() and not out.with_suffix(".lock").exists()


def test_exit_codes_refusal_2_failure_1_success_0(tmp_path: Path, data: dict[str, Any]) -> None:
    refused = run_script(["--curated", "/nonexistent", "--catalog", "/nonexistent.json", "--window", "is", "--cost", "SS06A", "--swap", "SWAPCUR",
                          "--family", "F1", "--symbol", "EURUSD", "--variant", "1", "--out", str(tmp_path / "new" / "job.json")])
    assert refused.returncode == 2 and "REFUSED" in refused.stderr and not (tmp_path / "new").exists()  # no file, no folder, no lock
    bad_cost = argv(data, tmp_path / "bad.json")
    bad_cost[bad_cost.index("--cost") + 1] = "S3"
    failed = run_script(bad_cost)
    assert failed.returncode == 1 and "unknown scenario" in json.loads((tmp_path / "bad.json").read_text(encoding="utf-8"))["error"]
    assert run_script(argv(data, tmp_path / "ok.json")).returncode == 0


def test_refusal_is_a_systemexit_with_code_2_and_the_message() -> None:
    err = ftr.Refusal("REFUSED: x")
    assert err.code == 2 and str(err) == "REFUSED: x" and isinstance(err, SystemExit)
    busy = ftr.Busy("BUSY: y")
    assert busy.code == 75 and str(busy) == "BUSY: y"


# ---------------------------------------------------------------------------------------------------------------- provenance of a run


def test_the_result_records_commit_tree_state_environment_and_dataset_manifest(tmp_path: Path, data: dict[str, Any]) -> None:
    out = tmp_path / "o.json"
    assert ftr.main(argv(data, out)) == 0
    led = json.loads(out.read_text(encoding="utf-8"))["ledger"]
    assert len(led["git_commit"]) == 40 and led["git_state"]["dirty"] in (True, False) and len(led["git_state"]["status_sha256"]) == 64
    env = led["environment"]
    assert env["python"] and env["numpy"] and len(env["pip_freeze_sha256"]) == 64 and env["packages"] > 5 and "nautilus_trader" in env and "tzdata" in env
    assert "seconds" in led["volatile_fields"] and "ledger.recorded_at" in led["volatile_fields"]
    for rel in ("vektorix/backtest/mt5_ticks.py", "vektorix/adapters/market_data/exness_ingest.py", "vektorix/backtest/run_lock.py",
                "vektorix/backtest/gap_stress.py", "scripts/family_trial_run.py", "scripts/trial_run.py"):
        assert len(led["code_sha256"][rel]) == 64, rel
    assert json.loads(out.read_text(encoding="utf-8"))["dataset_manifest"]["file"] == "INGESTION_MANIFEST.v1.json"


def test_a_code_commit_label_must_match_the_git_head(tmp_path: Path, data: dict[str, Any]) -> None:
    head = rp.resolve_commit(None)
    assert ftr.main(argv(data, tmp_path / "ok.json", "--code-commit", head)) == 0
    with pytest.raises(ftr.Refusal, match="differs from the git HEAD"):
        ftr.main(argv(data, tmp_path / "bad.json", "--code-commit", "a" * 40))
    with pytest.raises(ftr.Refusal, match="not a 40-digit"):
        ftr.main(argv(data, tmp_path / "bad2.json", "--code-commit", "HEAD"))
    assert not (tmp_path / "bad.json").exists()


def test_commit_resolution_without_git_needs_the_label(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rp, "_git", lambda *a, **k: None)  # the HSM: no git
    monkeypatch.delenv("VX_CODE_COMMIT", raising=False)
    with pytest.raises(rp.ProvenanceError, match="commit is unknown"):
        rp.resolve_commit(None)
    assert rp.resolve_commit("b" * 40) == "b" * 40
    monkeypatch.setenv("VX_CODE_COMMIT", "c" * 40)
    assert rp.resolve_commit(None) == "c" * 40
    monkeypatch.setenv("VX_CODE_COMMIT", "zz")
    with pytest.raises(rp.ProvenanceError, match="not a 40-digit"):
        rp.resolve_commit(None)
    assert rp.git_state() == {"dirty": None, "status_sha256": None}


def test_the_dataset_manifest_is_mandatory_and_chosen_by_version_number(tmp_path: Path) -> None:
    with pytest.raises(rp.ProvenanceError, match="no INGESTION_MANIFEST"):
        rp.dataset_manifest(tmp_path)
    for name in ("INGESTION_MANIFEST.json", "INGESTION_MANIFEST.v4.json", "INGESTION_MANIFEST.v10.json", "INGESTION_MANIFEST.v9.json"):
        (tmp_path / name).write_text(json.dumps({"n": name}), encoding="utf-8")
    assert rp.dataset_manifest(tmp_path)["file"] == "INGESTION_MANIFEST.v10.json"  # v10 > v9 > v4 (a text sort would pick v9)
    assert rp.dataset_manifest(tmp_path, str(tmp_path / "INGESTION_MANIFEST.json"))["file"] == "INGESTION_MANIFEST.json"
    with pytest.raises(rp.ProvenanceError, match="does not exist"):
        rp.dataset_manifest(tmp_path, str(tmp_path / "nope.json"))
    (tmp_path / "INGESTION_MANIFEST.v11.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(rp.ProvenanceError, match="not valid JSON"):
        rp.dataset_manifest(tmp_path)


def test_a_run_without_a_dataset_manifest_is_refused_before_anything_is_written(tmp_path: Path, data: dict[str, Any]) -> None:
    empty = tmp_path / "curated"
    (empty / "EURUSD").mkdir(parents=True)
    args = argv(data, tmp_path / "res" / "o.json")
    args[args.index("--curated") + 1] = str(empty)
    with pytest.raises(ftr.Refusal, match="no INGESTION_MANIFEST"):
        ftr.main(args)
    assert not (tmp_path / "res" / "o.json").exists() and not (tmp_path / "res" / "o.lock").exists()


def test_the_code_digest_names_every_file_and_a_missing_one_is_an_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    hashes = rp.code_hashes()
    assert set(hashes) == {*rp.CODE_FILES, *rp.SCRIPT_FILES} and all(len(v) == 64 for v in hashes.values())
    monkeypatch.setattr(rp, "REPO", tmp_path)
    with pytest.raises(rp.ProvenanceError, match="code files missing"):
        rp.code_hashes(tmp_path)


def test_verify_expected_sha(tmp_path: Path) -> None:
    f = tmp_path / "m.json"
    f.write_text("{}", encoding="utf-8")
    sha = rp.sha256_file(f)
    assert rp.verify_expected_sha("m", f, None) == sha and rp.verify_expected_sha("m", f, sha) == sha and rp.verify_expected_sha("m", None, None) is None
    f.write_text('{"EURUSD": 0.5}', encoding="utf-8")
    with pytest.raises(rp.ProvenanceError, match="changed after the manifest was written"):
        rp.verify_expected_sha("m", f, sha)
    with pytest.raises(rp.ProvenanceError, match="file is missing"):
        rp.verify_expected_sha("m", tmp_path / "gone.json", sha)


# ---------------------------------------------------------------------------------------------------------------- inputs that changed after the manifest


def w1_argv(d: dict[str, Any], out: Path, m_file: Path, *extra: str) -> list[str]:
    args = argv(d, out, "--rates", str(d["rates"]), "--w1-m-file", str(m_file), *extra)
    args[args.index("--swap") + 1] = "W1"
    return args


def test_a_replaced_m_file_stops_the_job_and_the_regenerated_manifest_differs(tmp_path: Path, data: dict[str, Any]) -> None:
    m_file = tmp_path / "m.json"
    m_file.write_text(json.dumps({"EURUSD": 0.01}), encoding="utf-8")
    reg = tmp_path / "registry.json"
    from vektorix.backtest import family_trials as ft

    reg.write_text(json.dumps(ft.build_registry()), encoding="utf-8")
    kw: dict[str, Any] = {"python": "py", "script": "family_trial_run.py", "curated": str(data["root"]), "catalog": str(data["catalog"]),
                          "registry_path": str(reg), "window": "tierb", "rates": str(data["rates"]), "w1_m_file": str(m_file)}
    ns = type("A", (), {"w1_m_file": str(m_file), "rates": str(data["rates"]), "catalog": str(data["catalog"]), "dataset_manifest": None,
                        "curated": str(data["root"])})()
    before = man.input_hashes(ns)
    assert {"w1_m", "rates", "catalog", "dataset_manifest"} <= set(before)
    jobs_before = man.build_jobs(ft.load_registry_v3(reg), man.PRESETS["wave2"], hashes=before, trials={"F1-EURUSD-tp1"}, **kw)
    sha_before = before["w1_m"]
    m_file.write_text(json.dumps({"EURUSD": 0.02}), encoding="utf-8")  # PRELIMINARY replaced by FINAL on the same path
    after = man.input_hashes(ns)
    jobs_after = man.build_jobs(ft.load_registry_v3(reg), man.PRESETS["wave2"], hashes=after, trials={"F1-EURUSD-tp1"}, **kw)
    assert after["w1_m"] != sha_before and jobs_before[0]["argv"] != jobs_after[0]["argv"]  # job_runner hashes argv: a different manifest
    assert jobs_before[0]["argv"][jobs_before[0]["argv"].index("--w1-m-sha256") + 1] == sha_before
    # a job that still carries the OLD announcement refuses to run on the NEW file
    old = w1_argv(data, tmp_path / "res" / "o.json", m_file, "--w1-m-sha256", sha_before)
    with pytest.raises(ftr.Refusal, match=r"the m file changed after the manifest was written"):
        ftr.main(old)
    assert not (tmp_path / "res").exists()
    assert ftr.main(w1_argv(data, tmp_path / "res" / "o.json", m_file, "--w1-m-sha256", after["w1_m"], "--rates-sha256", after["rates"],
                            "--catalog-sha256", after["catalog"], "--dataset-manifest-sha256", after["dataset_manifest"])) == 0


@pytest.mark.parametrize(("flag", "needle"), [("--rates-sha256", "the policy-rate table changed"), ("--catalog-sha256", "the gap catalogue changed"),
                                              ("--dataset-manifest-sha256", "the dataset manifest INGESTION_MANIFEST.v1.json changed")])
def test_every_announced_input_is_checked(tmp_path: Path, data: dict[str, Any], flag: str, needle: str) -> None:
    m_file = tmp_path / "m.json"
    m_file.write_text(json.dumps({"EURUSD": 0.01}), encoding="utf-8")
    with pytest.raises(ftr.Refusal, match=needle):
        ftr.main(w1_argv(data, tmp_path / "o.json", m_file, flag, "0" * 64))
    with pytest.raises(ftr.Refusal, match="belong to --swap W1 only"):
        ftr.main(argv(data, tmp_path / "o2.json", "--w1-m-sha256", "0" * 64))
    with pytest.raises(ftr.Refusal, match="command-line --w1-m has no hash"):
        ftr.main([*w1_argv(data, tmp_path / "o3.json", m_file, "--w1-m-sha256", "0" * 64), "--w1-m", "EURUSD=0.01"])


def test_the_manifest_passes_the_commit_for_a_machine_without_git(tmp_path: Path, data: dict[str, Any]) -> None:
    from vektorix.backtest import family_trials as ft

    reg = tmp_path / "registry.json"
    reg.write_text(json.dumps(ft.build_registry()), encoding="utf-8")
    jobs = man.build_jobs(ft.load_registry_v3(reg), man.PRESETS["acceptance"], python="py", script="s.py", curated="C", catalog="G.json", registry_path=str(reg),
                          window="tierb", trials={"F1-EURUSD-tp1"}, code_commit="d" * 40)
    argv_ = jobs[0]["argv"]
    assert argv_[argv_.index("--code-commit") + 1] == "d" * 40 and "--w1-m-sha256" not in argv_  # no W1 job: no m hash
