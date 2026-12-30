"""IS timestamp census: OOS guard, timestamps-only read, hash audit (synthetic files)."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import is_timestamp_census as census


def ms(y: int, mo: int, d: int, h: int, mi: int = 0) -> int:
    return int(datetime(y, mo, d, h, mi, tzinfo=UTC).timestamp()) * 1000


def test_guard_refuses_oos_and_empty() -> None:
    assert census.guard(["2017-04", "2021-12"]) == ["2017-04", "2021-12"]
    for bad in (["2022-01"], ["2015-12"], ["2021-12", "2022-01"], []):
        with pytest.raises(PermissionError):
            census.guard(bad)


def test_cli_refuses_oos_before_opening_anything(tmp_path: Path) -> None:
    with pytest.raises(PermissionError):
        census.main(["--curated", str(tmp_path / "nope"), "--catalog", str(tmp_path / "nope.json"), "--months", "2021-12:2022-01",
                     "--code-version", "x", "--out", str(tmp_path / "o.json")])
    assert not (tmp_path / "o.json").exists()


def test_census_reads_timestamps_only_and_reports_early_fridays(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for s in census.SYMBOLS:
        (tmp_path / s).mkdir()
        last = ms(2017, 7, 7, 19, 5) if s == "EURUSD" else ms(2017, 7, 7, 20, 58)
        ts = pa.array([ms(2017, 7, 3, 0), ms(2017, 7, 7, 12), last], pa.int64())
        # a price column exists but must never be read
        pq.write_table(pa.table({"ts": ts, "bid": pa.array([1, 2, 3], pa.int64())}), tmp_path / s / "2017-07.parquet")
    cat = tmp_path / "cat.json"
    cat.write_text(json.dumps({"catalog_version": 3, "gaps": [
        {"symbol": "EURUSD", "kind": "SOURCE_TRUNCATION", "start_ms": ms(2017, 7, 7, 19, 5), "end_ms": ms(2017, 7, 9, 21)}]}))
    read_cols: list[object] = []
    real = pq.read_table
    monkeypatch.setattr(census.pq, "read_table", lambda p, columns=None: read_cols.append(columns) or real(p, columns=columns))
    out = tmp_path / "out.json"
    assert census.main(["--curated", str(tmp_path), "--catalog", str(cat), "--months", "2017-07:2017-07",
                        "--code-version", "abc", "--out", str(out)]) == 0
    assert read_cols == [["ts"]] * 3
    res = json.loads(out.read_text())
    assert res["dataset_unchanged"] and res["code_version"] == "abc" and len(res["rows"]) == 3
    eur = next(r for r in res["rows"] if r["symbol"] == "EURUSD")
    assert eur["early_fridays"] == 4 and eur["gap_kinds"] == {"SOURCE_TRUNCATION": 1} and eur["defect_records"] == 1
    assert "bid" not in json.dumps(res)
    gbp = next(r for r in res["rows"] if r["symbol"] == "GBPUSD")
    first = gbp["fridays"][0]
    assert not first["early"] and first["minutes_short"] == 1.0, "20:58 is within 30 minutes of the 20:59 close"
    assert gbp["early_fridays"] == 3, "the three later Fridays have no tick at all in this synthetic file"
