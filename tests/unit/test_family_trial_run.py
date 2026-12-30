"""scripts/family_trial_run.py: the window guard acts before any file is opened, and a run writes the files the evaluation needs.

All data here is synthetic (random walks written to a temporary folder). The ``--allow-is`` flag appears only with that
synthetic data; no real month of 2017-04 or later is ever read.
"""

from __future__ import annotations

import gzip
import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

from tests.unit import _family_synth as fs
from vektorix.backtest import family_trials as ft
from vektorix.backtest import trials as trials_mod

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "family_trial_run.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("family_trial_run_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["family_trial_run_script"] = mod
    spec.loader.exec_module(mod)
    return mod


ftr = _load()


def gz_lines(path: Path) -> list[str]:
    with gzip.open(path, "rt", encoding="ascii") as fh:
        text = fh.read()
    body = text[:-1] if text.endswith("\n") else text
    return body.split("\n") if body else []


@pytest.fixture(scope="module")
def tierb_data(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    """F1 random walk of 40 weekdays from 2016-07-04 as month files (tier-B months, synthetic content)."""
    root = tmp_path_factory.mktemp("curated")
    sc = fs.scenario("F1", date(2016, 7, 4))
    first, last = fs.write_curated(root, "EURUSD", sc.ts, sc.bid, sc.ask, 5)
    return {"root": root, "months": f"{first}:{last}", "catalog": fs.write_catalog(root / "catalog.json")}


def args(data: dict[str, object], out: Path, *extra: str) -> list[str]:
    return ["--curated", str(data["root"]), "--catalog", str(data["catalog"]), "--window", "tierb", "--months", str(data["months"]),
            "--family", "F1", "--symbol", "EURUSD", "--variant", "1", "--cost", "SS06A", "--swap", "SWAPCUR", "--out", str(out), *extra]


# ----------------------------------------------------------------------------------------------------- refusal before any file


@pytest.fixture
def no_files(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a: object, **_k: object) -> None:
        raise AssertionError("a file was opened before the window guard refused the run")

    monkeypatch.setattr(trials_mod, "load_ticks", boom)
    monkeypatch.setattr(trials_mod, "load_flags", boom)
    monkeypatch.setattr(Path, "read_text", boom)
    monkeypatch.setattr(Path, "read_bytes", boom)
    monkeypatch.setattr(Path, "open", boom)


COMMON = ["--curated", "/nonexistent/curated", "--catalog", "/nonexistent/catalog.json", "--registry", "/nonexistent/r.json",
          "--trial", "F2-EURUSD-k1.0", "--cost", "SS06A", "--swap", "SWAPCUR"]


def test_is_without_the_flag_is_refused_before_any_file_is_opened(no_files: None, tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match=r"REFUSED.*--allow-is"):
        ftr.main([*COMMON, "--window", "is", "--out", str(tmp_path / "o.json")])
    with pytest.raises(SystemExit, match=r"REFUSED.*--allow-is"):
        ftr.main([*COMMON, "--window", "is", "--months", "2017-03:2017-05", "--out", str(tmp_path / "o.json")])
    assert not (tmp_path / "o.json").exists()


@pytest.mark.parametrize("window", ["tierb", "is"])
@pytest.mark.parametrize("months", ["2022-01:2022-02", "2021-12:2022-01", "2025-01:2026-09", "2016-01:2024-12"])
@pytest.mark.parametrize("flag", [[], ["--allow-is"]])
def test_every_month_from_2022_is_refused_before_any_file_is_opened(no_files: None, tmp_path: Path, window: str, months: str,
                                                                    flag: list[str]) -> None:
    with pytest.raises(SystemExit, match=r"REFUSED.*OOS / hold-out"):
        ftr.main([*COMMON, "--window", window, "--months", months, *flag, "--out", str(tmp_path / "o.json")])
    assert not (tmp_path / "o.json").exists()


@pytest.mark.parametrize("months", ["2017-04:2017-04", "2016-06:2017-05"])
def test_tierb_refuses_2017_04_and_later_even_with_the_flag(no_files: None, tmp_path: Path, months: str) -> None:
    with pytest.raises(SystemExit, match=r"REFUSED.*outside tier B"):
        ftr.main([*COMMON, "--window", "tierb", "--months", months, "--allow-is", "--out", str(tmp_path / "o.json")])


def test_policy_p4_is_refused(tmp_path: Path, tierb_data: dict[str, object]) -> None:
    with pytest.raises(SystemExit, match="policy P4"):
        ftr.main(args(tierb_data, tmp_path / "o.json", "--policy", "P4"))


# ----------------------------------------------------------------------------------------------------- what a run writes


def test_rehearsal_writes_counts_and_digests_but_no_outcome(tmp_path: Path, tierb_data: dict[str, object]) -> None:
    out = tmp_path / "res" / "r.json"
    assert ftr.main(args(tierb_data, out)) == 0
    meta = json.loads(out.read_text(encoding="utf-8"))
    assert sorted(p.name for p in out.parent.iterdir()) == ["r.json"]  # no trade list, no equity file
    assert meta["error"] is None and meta["mode"] == "rehearsal" and meta["outcomes_in_json"] is False and meta["oos_opened"] is False
    assert meta["g9"]["entries"] == meta["events_by_kind"]["ENTRY"] > 0
    assert len(meta["log_sha256"]) == 64 and meta["trial"] == "F1-EURUSD-tp1" and meta["window"] == "tierb"
    text = json.dumps(meta)
    for forbidden in ("net_usd", "profit", "expectancy", "drawdown", "balance_usd", "n_trades", "reconciliation"):
        assert forbidden not in text


def test_full_mode_writes_five_verifiable_files(tmp_path: Path, tierb_data: dict[str, object]) -> None:
    out = tmp_path / "F1-EURUSD-tp1.reference.SS06A.SWAPCUR.json"
    assert ftr.main(args(tierb_data, out, "--mode", "full")) == 0
    meta = json.loads(out.read_text(encoding="utf-8"))
    assert sorted(meta["log_files"]) == sorted(ft.LOG_TAGS)
    base = tmp_path / "F1-EURUSD-tp1.reference.SS06A.SWAPCUR"
    for tag, entry in meta["log_files"].items():
        lines = gz_lines(Path(f"{base}.{tag}.csv.gz"))
        assert len(lines) == entry["rows"] and ft.rows_sha256(lines) == entry["sha256_of_rows"]
    events, days, costs = (gz_lines(Path(f"{base}.{t}.csv.gz")) for t in ("events", "days", "costs"))
    assert ft.combined_sha256(events, days, costs) == meta["log_sha256"]
    assert meta["n_trades"] == len(gz_lines(Path(f"{base}.trades.csv.gz"))) == len(costs) > 0
    assert meta["reconciliation"]["ok"] is True and meta["reconciliation"]["n_trades"] == meta["n_trades"]
    assert all(len(r.split(",")) == len(ft.TRADE_COLUMNS) for r in gz_lines(Path(f"{base}.trades.csv.gz")))
    assert meta["columns"]["equity"] == list(ft.EQUITY_COLUMNS)
    assert meta["ledger"]["code_sha256"]["vektorix/backtest/family_trials.py"] and meta["ledger"]["environment"]["python"]


def test_the_run_is_deterministic_and_the_policy_view_changes_nothing_without_flags(tmp_path: Path, tierb_data: dict[str, object]) -> None:
    a, b, c = (tmp_path / f"{n}.json" for n in "abc")
    assert ftr.main(args(tierb_data, a)) == 0 and ftr.main(args(tierb_data, b)) == 0
    assert ftr.main(args(tierb_data, c, "--policy", "P2")) == 0
    ma, mb, mc = (json.loads(p.read_text(encoding="utf-8")) for p in (a, b, c))
    assert ma["log_sha256"] == mb["log_sha256"]
    assert mc["policy"] == "P2" and mc["log_sha256"] == ma["log_sha256"]  # synthetic ticks carry no flags: P2 blocks nothing


def test_trial_and_registry_path_records_the_registry_sha(tmp_path: Path, tierb_data: dict[str, object]) -> None:
    reg = tmp_path / "reg.json"
    reg.write_text(json.dumps(ft.build_registry()), encoding="utf-8")
    out = tmp_path / "o.json"

    def reg_args(trial: str) -> list[str]:
        return ["--curated", str(tierb_data["root"]), "--catalog", str(tierb_data["catalog"]), "--window", "tierb", "--months",
                str(tierb_data["months"]), "--registry", str(reg), "--trial", trial, "--cost", "SS06A", "--swap", "SWAP0", "--out", str(out)]

    assert ftr.main(reg_args("F1-EURUSD-tp2")) == 0
    meta = json.loads(out.read_text(encoding="utf-8"))
    assert meta["variant"] == "2" and meta["registry_sha256"] == ftr.sha256_file(reg)
    with pytest.raises(SystemExit, match="not in the registry"):
        ftr.main(reg_args("F1-EURUSD-tp9"))
    with pytest.raises(SystemExit, match="excludes"):
        ftr.main([*reg_args("F1-EURUSD-tp2"), "--family", "F1"])


def test_a_failing_run_stores_its_error_and_exits_non_zero(tmp_path: Path, tierb_data: dict[str, object]) -> None:
    argv = [("S3" if x == "SS06A" else x) for x in args(tierb_data, tmp_path / "o.json")]
    assert ftr.main(argv) == 1
    assert "unknown scenario" in json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))["error"]


def test_p3_runs_on_the_duplicate_free_view_and_p2_does_not_drop_ticks(tmp_path: Path) -> None:
    import numpy as np

    sc = fs.scenario("F1", date(2016, 7, 4))
    flags = np.zeros(len(sc.ts), dtype=np.uint16)
    flags[::7] = 1  # exness_ingest.F_DUPLICATE
    root = tmp_path / "dup"
    first, last = fs.write_curated(root, "EURUSD", sc.ts, sc.bid, sc.ask, 5, flags)
    data = {"root": root, "months": f"{first}:{last}", "catalog": fs.write_catalog(tmp_path / "c.json")}
    metas = {}
    for pol in ("P0", "P2", "P3"):
        out = tmp_path / f"{pol}.json"
        assert ftr.main(args(data, out, "--policy", pol)) == 0
        metas[pol] = json.loads(out.read_text(encoding="utf-8"))
    n = len(sc.ts)
    dup = int(flags.sum())
    assert metas["P3"]["duplicate_rows_dropped"] == dup > 0
    assert metas["P3"]["ticks"] == n - dup and metas["P0"]["ticks"] == n
    assert metas["P0"]["duplicate_rows_dropped"] == metas["P2"]["duplicate_rows_dropped"] == 0 and metas["P2"]["ticks"] == n
    assert metas["P3"]["policy"] == "P3" and metas["P3"]["trial"] == "F1-EURUSD-tp1"


# ----------------------------------------------------------------------------------------------------- the is window (synthetic data only)


@pytest.fixture(scope="module")
def is_data(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    """Synthetic F4 and F1 random walks dated 2017-03-01 on, in a temporary folder (the content is not market data)."""
    root = tmp_path_factory.mktemp("curated_is")
    sc = fs.scenario("F4", date(2017, 3, 1))
    first, last = fs.write_curated(root, "EURUSD", sc.ts, sc.bid, sc.ask, 5)
    return {"root": root, "months": f"{first}:{last}", "catalog": fs.write_catalog(root / "catalog.json")}


def is_args(data: dict[str, object], out: Path, variant: str, *extra: str) -> list[str]:
    return ["--curated", str(data["root"]), "--catalog", str(data["catalog"]), "--window", "is", "--months", str(data["months"]),
            "--family", "F4", "--symbol", "EURUSD", "--variant", variant, "--cost", "SS06A", "--swap", "SWAPCUR", "--out", str(out), *extra]


def test_is_window_with_the_flag_runs_on_synthetic_data_and_trades_only_from_april(tmp_path: Path, is_data: dict[str, object]) -> None:
    out = tmp_path / "o.json"
    assert ftr.main(is_args(is_data, out, "10", "--allow-is", "--mode", "full")) == 0
    meta = json.loads(out.read_text(encoding="utf-8"))
    assert meta["window"] == "is" and meta["trade_from"] == "2017-04" and meta["allow_is"] is True
    assert meta["warmup_bars"]["available"] >= meta["warmup_bars"]["required"] == 21
    trades = gz_lines(tmp_path / "o.trades.csv.gz")
    april = ft.month_start_ms("2017-04")
    assert trades and all(int(t.split(",")[2]) >= april for t in trades)  # entry_ms column
    assert meta["trade_from_tick"] > 0


def test_is_window_checks_the_warmup_before_the_run(tmp_path: Path, is_data: dict[str, object]) -> None:
    out = tmp_path / "o.json"
    assert ftr.main(is_args(is_data, out, "60", "--allow-is")) == 1  # F4 N=60 needs 61 bars, March 2017 holds about 23
    err = json.loads(out.read_text(encoding="utf-8"))["error"]
    assert "warm-up" in err and "needs 61" in err


# ----------------------------------------------------------------------------------------------------- W1, G-stress, provenance


@pytest.fixture(scope="module")
def w1_data(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    """F4 random walk from 2016-07-04 (positions held over rollovers), WEEKEND records from its gaps, synthetic rates, an ingestion manifest."""
    root = tmp_path_factory.mktemp("curated_w1")
    sc = fs.scenario("F4", date(2016, 7, 4))
    first, last = fs.write_curated(root, "EURUSD", sc.ts, sc.bid, sc.ask, 5)
    (root / "INGESTION_MANIFEST.v4.json").write_text('{"synthetic": true}', encoding="utf-8")
    m_file = root / "m.json"
    m_file.write_text(json.dumps({"EURUSD": 0.01}), encoding="utf-8")
    return {"root": root, "months": f"{first}:{last}", "catalog": fs.write_catalog(root / "catalog.json", sc.ts), "rates": fs.write_rates(root / "rates.csv"),
            "m_file": m_file}


def w1_args(d: dict[str, object], out: Path, *extra: str) -> list[str]:
    return ["--curated", str(d["root"]), "--catalog", str(d["catalog"]), "--window", "tierb", "--months", str(d["months"]), "--family", "F4",
            "--symbol", "EURUSD", "--variant", "10", "--cost", "SS06A", "--swap", "W1", "--gap", "G90", "--rates", str(d["rates"]),
            "--w1-m-file", str(d["m_file"]), "--out", str(out), *extra]


def test_w1_g90_run_records_the_view_and_every_hash(tmp_path: Path, w1_data: dict[str, object]) -> None:
    out = tmp_path / "o.json"
    assert ftr.main(w1_args(w1_data, out, "--mode", "full")) == 0
    meta = json.loads(out.read_text(encoding="utf-8"))
    assert meta["swap"] == "W1" and meta["gap"] == "G90" and meta["scenario"] == "SS06A-W1" and meta["error"] is None
    assert meta["gap_stress"]["view"] == "G90" and meta["gap_stress"]["delta_points"] == 214 and meta["gap_stress"]["closures_found"] > 0
    assert meta["w1"]["m"] == {"EURUSD": 0.01} and meta["w1"]["rates_sha256"] == ftr.sha256_file(Path(str(w1_data["rates"])))
    assert meta["w1"]["m_source"]["sha256"] == ftr.sha256_file(Path(str(w1_data["m_file"])))
    assert meta["catalog_sha256"] == ftr.sha256_file(Path(str(w1_data["catalog"])))
    assert meta["dataset_manifest"]["file"] == "INGESTION_MANIFEST.v4.json" and len(meta["dataset_manifest"]["sha256"]) == 64
    led = meta["ledger"]
    assert all(led["code_sha256"][f"vektorix/backtest/{n}"] for n in ("gap_stress.py", "w1_swap.py", "family_trials.py")) and led["environment"]["python"]
    assert meta["reconciliation"]["ok"] is True and meta["n_trades"] > 0
    legacy = tmp_path / "legacy.json"
    assert ftr.main(["--curated", str(w1_data["root"]), "--catalog", str(w1_data["catalog"]), "--window", "tierb", "--months", str(w1_data["months"]),
                     "--family", "F4", "--symbol", "EURUSD", "--variant", "10", "--cost", "SS06A", "--swap", "SWAPCUR", "--out", str(legacy)]) == 0
    old = json.loads(legacy.read_text(encoding="utf-8"))
    assert old["gap"] == "GH" and old["gap_stress"] == {"view": "GH", "delta_points": None} and old["w1"] is None and "swap" in old


def test_w1_needs_rates_and_m_and_they_belong_to_w1_only(tmp_path: Path, w1_data: dict[str, object]) -> None:
    base = w1_args(w1_data, tmp_path / "o.json")
    no_rates = [x for i, x in enumerate(base) if x != "--rates" and base[i - 1] != "--rates"]
    with pytest.raises(SystemExit, match="needs --rates"):
        ftr.main(no_rates)
    with pytest.raises(SystemExit, match="W1 only"):
        ftr.main([("SWAPCUR" if x == "W1" else x) for x in base])
    with pytest.raises(SystemExit, match="REFUSED: gap view G95"):
        ftr.main([("G95" if x == "G90" else x) for x in base])
    other = tmp_path / "m2.json"
    other.write_text(json.dumps({"GBPUSD": 0.01}), encoding="utf-8")
    with pytest.raises(SystemExit, match="no m for EURUSD"):
        ftr.main([(str(other) if x == str(w1_data["m_file"]) else x) for x in base])


def test_a_command_line_m_overrides_the_file(tmp_path: Path, w1_data: dict[str, object]) -> None:
    out = tmp_path / "o.json"
    assert ftr.main(w1_args(w1_data, out, "--w1-m", "EURUSD=0.02")) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["w1"]["m"] == {"EURUSD": 0.02}
