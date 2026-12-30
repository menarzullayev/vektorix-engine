"""scripts/f2_signal_counts.py on a SMALL synthetic Parquet fixture (never real data): CLI, counts, tier-B guard."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tests.fixtures import f2_scenarios as fx
from vektorix.backtest import f2_reference as f2
from vektorix.backtest import f2_windows as w
from vektorix.backtest.data_policy import GapIndex

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "f2_signal_counts.py"
MONTHS = ["2016-05", "2016-06", "2016-07", "2016-08"]
CLOSURE = {"symbol": "EURUSD", "kind": "HOLIDAY_CLOSURE", "start_ms": fx.utc(2016, 5, 27, 21), "end_ms": fx.utc(2016, 5, 31, 0, 0, 1)}
GAP = {"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": fx.utc(2016, 6, 15, 7, 30), "end_ms": fx.utc(2016, 6, 15, 7, 40)}


def write_fixture(tmp_path: Path) -> tuple[Path, Path, fx.Scenario]:
    sc = fx.random_walk(1, days=70)
    month = np.array([np.datetime64(int(t), "ms").astype("datetime64[M]").astype(str) for t in sc.ts])
    root = tmp_path / "curated"
    (root / "EURUSD").mkdir(parents=True)
    schema = pa.schema([("ts", pa.timestamp("ms")), ("bid_i", pa.int64()), ("ask_i", pa.int64())],
                       metadata={b"vektorix.price_decimals": b"5"})
    for m in sorted(set(month.tolist())):
        sel = month == m
        table = pa.table({"ts": pa.array(sc.ts[sel], pa.timestamp("ms")), "bid_i": sc.bid[sel], "ask_i": sc.ask[sel]}, schema=schema)
        pq.write_table(table, root / "EURUSD" / f"{m}.parquet")
    catalog = tmp_path / "gaps_catalog.json"
    catalog.write_text(json.dumps({"gaps": [CLOSURE, GAP]}), encoding="utf-8")
    return root, catalog, sc


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=ROOT, check=False)


def test_counts_match_a_direct_reference_run(tmp_path: Path) -> None:
    root, catalog, sc = write_fixture(tmp_path)
    out = tmp_path / "counts.json"
    done = run_cli("--curated", str(root), "--catalog", str(catalog), "--symbol", "EURUSD", "--months", "2016-05:2016-08",
                   "--k", "0.5,1.0,1.5", "--out", str(out))
    assert done.returncode == 0, done.stderr
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["symbol"] == "EURUSD" and data["months"] == ["2016-05", "2016-08"] and data["policy"] == "P0"
    assert data["l3"] == {"s_med": 7, "min_stop_points": 105} and data["holiday_days_removed"] == 1
    assert data["ticks"] == len(sc.ts) and set(data["results"]) == {"0.5", "1.0", "1.5"}
    windows = w.build_days(MONTHS, w.holiday_closures({"gaps": [CLOSURE, GAP]}, "EURUSD"))
    assert "2016-05-30" not in [d.day_key for d in windows]
    gaps = GapIndex([CLOSURE, GAP], "EURUSD")
    for k in (0.5, 1.0, 1.5):
        log = f2.run(sc.ts, sc.bid, sc.ask, windows, sc.spec, f2.Variant.of(k), in_gap=gaps.in_gap)
        res = data["results"][str(k)]
        n_entry = sum(1 for e in log.events if e[2] == "ENTRY")
        assert res["entries"] == n_entry and res["trading_days_in_table"] == len(windows)
        assert res["days_with_signal"] == n_entry + sum(res["skips"].values())
        assert sum(res["skips"].values()) == sum(1 for e in log.events if e[2] == "SKIP")
        assert res["no_signal"]["WARMUP_M20"] == 20 and (k > 0.5 or res["days_with_signal"] > 0)
        assert res["days_with_window_ticks"] == 69, "70 walk days minus the closure day, which is not in the table"
    assert data["results"]["0.5"]["entries"] >= data["results"]["1.0"]["entries"] >= data["results"]["1.5"]["entries"]


def test_the_output_holds_counts_only(tmp_path: Path) -> None:
    root, catalog, _ = write_fixture(tmp_path)
    out = tmp_path / "counts.json"
    assert run_cli("--curated", str(root), "--catalog", str(catalog), "--symbol", "EURUSD", "--months", "2016-05:2016-08", "--out", str(out)).returncode == 0
    text = json.dumps(json.loads(out.read_text(encoding="utf-8"))["results"]).lower()
    for forbidden in ("profit", "pnl", "win_rate", "balance\":", "drawdown", "profit_factor"):
        assert forbidden not in text
    for res in json.loads(out.read_text(encoding="utf-8"))["results"].values():
        assert all(isinstance(v, int) for v in [res["entries"], res["days_with_signal"], *res["skips"].values(), *res["no_signal"].values()])


@pytest.mark.parametrize("months", ["2017-04:2017-04", "2016-05:2017-04", "2015-12:2016-01"])
def test_months_outside_tier_b_are_refused_before_any_file_is_opened(tmp_path: Path, months: str) -> None:
    out = tmp_path / "counts.json"
    done = run_cli("--curated", str(tmp_path / "does_not_exist"), "--catalog", str(tmp_path / "no.json"), "--symbol", "EURUSD",
                   "--months", months, "--out", str(out))
    assert done.returncode != 0 and "REFUSED" in done.stderr and not out.exists()
