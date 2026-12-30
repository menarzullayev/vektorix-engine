"""Golden tests for the Exness ingestion pipeline (offline, synthetic ZIPs)."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow.parquet as pq
import pytest

from vektorix.adapters.market_data import exness_ingest as ex

HEADER = '"Exness","Symbol","Timestamp","Bid","Ask"'


def _zip(path: Path, rows: list[tuple[str, str, str]], symbol: str = "EURUSD", header: str = HEADER) -> Path:
    body = "\n".join(f'"exness","{symbol}","{ts}",{b},{a}' for ts, b, a in rows)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(path.name.replace(".zip", ".csv"), header + "\n" + body + "\n")
    return path


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _flags(out: Path, symbol: str = "EURUSD", ym: str = "2024-03") -> pd.DataFrame:
    return pq.read_table(out / symbol / f"{ym}.parquet").to_pandas()


def _calm(n: int = 120, start_min: int = 0) -> list[tuple[str, str, str]]:
    """n calm London-session ticks (spread 1 pip, flat price) on a Tuesday, ms precision."""
    return [
        (f"2024-03-05 08:{(start_min + i) // 60:02d}:{(start_min + i) % 60:02d}.{(i * 7) % 1000:03d}Z", "1.1", "1.1001")
        for i in range(n)
    ]


def test_raw_preserved_scaled_ints_and_float_noise_flag(tmp_path: Path) -> None:
    rows = [("2024-03-05 08:00:00.100Z", "1.2231500000000001", "1.22325"), ("2024-03-05 08:00:01.100Z", "1.2232", "1.2233")]
    z = _zip(tmp_path / "Exness_EURUSD_2024_03.zip", rows)
    meta, action = ex.ingest_zip(z, tmp_path / "out")
    df = _flags(tmp_path / "out")
    assert action == "ingested" and len(df) == 2 == meta["rows_raw"]  # nothing dropped
    assert df["bid_raw"].iloc[0] == float("1.2231500000000001")  # raw kept exactly
    assert list(df["bid_i"]) == [122315, 122320] and list(df["ask_i"]) == [122325, 122330]
    assert df["flags"].iloc[0] & ex.F_FLOAT_NOISE and not df["flags"].iloc[1] & ex.F_FLOAT_NOISE
    assert not df["flags"].iloc[0] & ex.F_OFF_GRID


def test_off_grid_price_is_flagged_not_rounded_away(tmp_path: Path) -> None:
    z = _zip(tmp_path / "Exness_EURUSD_2024_03.zip", [("2024-03-05 08:00:00.100Z", "1.2231549", "1.22325")])
    ex.ingest_zip(z, tmp_path / "out")
    df = _flags(tmp_path / "out")
    assert df["flags"].iloc[0] & ex.F_OFF_GRID
    assert df["bid_raw"].iloc[0] == 1.2231549  # the raw value survives


def test_duplicates_flagged_and_counted_separately(tmp_path: Path) -> None:
    r = ("2024-03-05 08:00:00.100Z", "1.1", "1.1001")
    z = _zip(tmp_path / "Exness_EURUSD_2024_03.zip", [r, r, r, ("2024-03-05 08:00:01.100Z", "1.1", "1.1001")])
    meta, _ = ex.ingest_zip(z, tmp_path / "out")
    assert (meta["rows_raw"], meta["rows_dedup"], meta["flag_counts"]["duplicate"]) == (4, 2, 2)
    df = _flags(tmp_path / "out")
    assert [bool(f & ex.F_DUPLICATE) for f in df["flags"]] == [False, True, True, False]


def test_timestamp_precision_is_dataset_metadata(tmp_path: Path) -> None:
    sec = _zip(tmp_path / "Exness_EURUSD_2016_01.zip", [(f"2016-01-05 08:00:{i:02d}.000Z", "1.1", "1.1001") for i in range(30)])
    msec = _zip(tmp_path / "Exness_EURUSD_2024_03.zip", _calm(30))
    m1, _ = ex.ingest_zip(sec, tmp_path / "out")
    m2, _ = ex.ingest_zip(msec, tmp_path / "out")
    assert (m1["ts_precision"], m2["ts_precision"]) == ("second", "millisecond")
    assert "second-resolution timestamps" in m1["reasons"]
    schema = pq.read_schema(tmp_path / "out" / "EURUSD" / "2016-01.parquet")
    assert schema.metadata[b"vektorix.ts_precision"] == b"second"
    assert schema.metadata[b"vektorix.unverified_source"] == b"true"


def test_crossed_quote_fails_and_is_kept(tmp_path: Path) -> None:
    z = _zip(tmp_path / "Exness_EURUSD_2024_03.zip", [("2024-03-05 08:00:00.100Z", "1.1002", "1.1001")])
    meta, _ = ex.ingest_zip(z, tmp_path / "out")
    assert meta["status"] == "FAIL" and meta["rows_raw"] == 1
    assert _flags(tmp_path / "out")["flags"].iloc[0] & ex.F_CROSSED


def test_spread_and_jump_outliers_flagged_not_removed(tmp_path: Path) -> None:
    rows = _calm(150)
    rows.insert(100, ("2024-03-05 08:01:40.500Z", "1.098", "1.102"))  # 40-pip spread
    rows.insert(120, ("2024-03-05 08:01:59.100Z", "1.115", "1.1151"))  # +1.4% jump within seconds (keeps ts order)
    z = _zip(tmp_path / "Exness_EURUSD_2024_03.zip", rows)
    meta, _ = ex.ingest_zip(z, tmp_path / "out")
    df = _flags(tmp_path / "out")
    assert meta["rows_raw"] == len(rows) == len(df)
    assert df["flags"].iloc[100] & ex.F_SPREAD_OUTLIER
    assert df["flags"].iloc[120] & ex.F_JUMP_OUTLIER
    assert int(((df["flags"] & ex.F_SPREAD_OUTLIER) != 0).sum()) == 1  # calm ticks are not flagged
    assert meta["status"] == "WARN"


def test_holiday_window_and_sessions(tmp_path: Path) -> None:
    rows = [("2024-01-01 22:05:29.611Z", "1.27377", "1.27777"), ("2024-03-05 08:00:00.100Z", "1.1", "1.1001")]
    ex.ingest_zip(_zip(tmp_path / "Exness_GBPUSD_2024_01.zip", rows[:1], symbol="GBPUSD"), tmp_path / "out")
    df = _flags(tmp_path / "out", "GBPUSD", "2024-01")
    assert df["flags"].iloc[0] & ex.F_HOLIDAY_WINDOW and df["session"].iloc[0] == ex.S_ROLLOVER
    ts = pd.to_datetime(pd.Series(["2024-03-05 08:00:00", "2024-03-05 13:00:00", "2024-03-05 18:00:00", "2024-03-05 23:30:00", "2024-03-09 12:00:00"]), utc=True)
    assert list(ex.classify_sessions(ts)) == [ex.S_LONDON, ex.S_OVERLAP, ex.S_NY, ex.S_ASIA, ex.S_CLOSED]
    assert not ex.holiday_window(ts).any()


def test_unexplained_gap_found_expected_gaps_not(tmp_path: Path) -> None:
    rows = [
        ("2024-03-05 12:00:00.100Z", "1.1", "1.1001"),
        ("2024-03-05 14:00:00.100Z", "1.1", "1.1001"),  # 2 h hole mid-session
        ("2024-03-08 21:59:00.100Z", "1.1", "1.1001"),
        ("2024-03-10 22:01:00.100Z", "1.1", "1.1001"),  # normal weekend
    ]
    meta, _ = ex.ingest_zip(_zip(tmp_path / "Exness_EURUSD_2024_03.zip", rows), tmp_path / "out")
    assert meta["gaps_unexplained_count"] >= 1
    assert any(abs(g["hours"] - 2.0) < 0.01 for g in meta["gaps_unexplained"])
    assert all(g["start"] != "2024-03-08T21:59:00.100000+00:00" for g in meta["gaps_unexplained"])


def test_idempotent_raw_untouched_and_manifest_stable(tmp_path: Path) -> None:
    z = _zip(tmp_path / "Exness_EURUSD_2024_03.zip", _calm(60))
    before = _sha(z)
    out, manifest = tmp_path / "out", tmp_path / "manifest.json"
    m1, a1 = ex.ingest_zip(z, out)
    parquet = out / "EURUSD" / "2024-03.parquet"
    bytes1, mtime1 = parquet.read_bytes(), parquet.stat().st_mtime_ns
    ex.build_manifest(out, manifest)
    manifest1 = manifest.read_bytes()
    m2, a2 = ex.ingest_zip(z, out)
    ex.build_manifest(out, manifest)
    assert (a1, a2) == ("ingested", "skipped")
    assert parquet.read_bytes() == bytes1 and parquet.stat().st_mtime_ns == mtime1
    assert m2["ingested_at"] == m1["ingested_at"] and manifest.read_bytes() == manifest1
    assert _sha(z) == before  # raw ZIP never modified
    assert len(list(out.glob("*/*.parquet"))) == 1  # no duplicate dataset


def test_changed_source_is_reingested_and_force_keeps_ingest_time(tmp_path: Path) -> None:
    z = _zip(tmp_path / "Exness_EURUSD_2024_03.zip", _calm(40))
    out = tmp_path / "out"
    m1, _ = ex.ingest_zip(z, out)
    _zip(z, _calm(50))  # new content under the same name
    m2, a2 = ex.ingest_zip(z, out)
    assert a2 == "ingested" and m2["rows_raw"] == 50 and m2["source_sha256"] != m1["source_sha256"]
    m3, a3 = ex.ingest_zip(z, out, force=True)
    assert a3 == "ingested" and m3["ingested_at"] == m2["ingested_at"]


def test_manifest_totals_and_provenance(tmp_path: Path) -> None:
    out = tmp_path / "out"
    ex.ingest_zip(_zip(tmp_path / "Exness_EURUSD_2024_03.zip", _calm(30)), out)
    ex.ingest_zip(_zip(tmp_path / "Exness_XAUUSD_2024_03.zip", [("2024-03-05 08:00:00.100Z", "2150.250", "2150.400")], symbol="XAUUSD"), out)
    man = ex.build_manifest(out, tmp_path / "m.json")
    assert man["files"] == 2 and man["rows_raw"] == 31 and man["provenance_status"] == "unverified_source"
    assert json.loads((tmp_path / "m.json").read_text())["entries"][0]["symbol"] == "EURUSD"
    entry = man["entries"][1]
    assert entry["price_decimals"] == 3 and len(entry["source_sha256"]) == 64


@pytest.mark.parametrize(
    ("name", "rows", "symbol", "header", "match"),
    [
        ("Exness_EURUSD_2024_03.zip", [("2024-03-05 08:00:00.100Z", "1.1", "1.1001")], "EURUSD", '"A","B","C","D","E"', "unexpected columns"),
        ("Exness_EURUSD_2024_03.zip", [("2024-03-05 08:00:00.100Z", "1.1", "1.1001")], "GBPUSD", HEADER, "does not match"),
        ("Exness_JPYUSD_2024_03.zip", [("2024-03-05 08:00:00.100Z", "1.1", "1.1001")], "JPYUSD", HEADER, "no instrument spec"),
        ("bad_name.zip", [("2024-03-05 08:00:00.100Z", "1.1", "1.1001")], "EURUSD", HEADER, "unexpected file name"),
        ("Exness_EURUSD_2024_03.zip", [], "EURUSD", HEADER, "no ticks"),
    ],
)
def test_invalid_inputs_are_rejected(tmp_path: Path, name: str, rows: list[tuple[str, str, str]], symbol: str, header: str, match: str) -> None:
    z = _zip(tmp_path / name, rows, symbol=symbol, header=header)
    with pytest.raises(ValueError, match=match):
        ex.ingest_zip(z, tmp_path / "out")


def test_zip_with_two_members_is_rejected(tmp_path: Path) -> None:
    p = tmp_path / "Exness_EURUSD_2024_03.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("a.csv", HEADER + "\n")
        zf.writestr("payload.exe", "MZ")
    with pytest.raises(ValueError, match="exactly one"):
        ex.ingest_zip(p, tmp_path / "out")


def test_scaled_price_overflow_is_rejected() -> None:
    spec = ex.Spec("EURUSD", 5)
    bad = pd.Series([30000.0, 30000.0])  # 30000 * 1e5 > int32
    with pytest.raises(ValueError, match="int32"):
        ex.compute_flags(
            pd.Series([0, 1]).to_numpy(), bad.to_numpy(), bad.to_numpy(), spec, pd.Series([2, 2]).to_numpy(), pd.Series([False, False]).to_numpy()
        )


def test_out_of_order_timestamp_is_flagged_and_fails(tmp_path: Path) -> None:
    rows = [("2024-03-05 08:00:05.000Z", "1.1", "1.1001"), ("2024-03-05 08:00:04.000Z", "1.1", "1.1001")]
    meta, _ = ex.ingest_zip(_zip(tmp_path / "Exness_EURUSD_2024_03.zip", rows), tmp_path / "out")
    assert meta["status"] == "FAIL" and meta["flag_counts"]["non_monotonic"] == 1
    assert _flags(tmp_path / "out")["flags"].iloc[1] & ex.F_NON_MONOTONIC


def test_early_friday_close_weekend_gap_is_expected_but_midweek_hole_is_not(tmp_path: Path) -> None:
    rows = [
        ("2024-03-08 19:05:40.100Z", "1.1", "1.1001"),  # early Friday close
        ("2024-03-10 23:00:01.100Z", "1.1", "1.1001"),  # Sunday reopen
        ("2024-03-11 00:00:00.100Z", "1.1", "1.1001"),  # 1 h after reopen: rollover-type, expected
        ("2024-03-13 12:00:00.100Z", "1.1", "1.1001"),  # 60 h hole Mon-Wed
    ]
    meta, _ = ex.ingest_zip(_zip(tmp_path / "Exness_EURUSD_2024_03.zip", rows), tmp_path / "out")
    assert [g["start"][:10] for g in meta["gaps_unexplained"]] == ["2024-03-11"]
    assert meta["gaps_unexplained"][0]["weekday"] == "Monday"


def test_csv_text_is_recoverable_from_curated_values(tmp_path: Path) -> None:
    rows = [
        ("2024-03-05 08:00:00.100Z", "2150", "2150.25"),  # integer-valued gold price is written without ".0"
        ("2024-03-05 08:00:01.100Z", "2150.5", "2150.75"),
    ]
    meta, _ = ex.ingest_zip(_zip(tmp_path / "Exness_XAUUSD_2024_03.zip", rows, symbol="XAUUSD"), tmp_path / "out")
    assert meta["roundtrip_mismatch"] == {"ts": 0, "bid": 0, "ask": 0} and meta["status"] != "FAIL"
    noisy = [("2024-03-05 08:00:00.100Z", "1.2231500000000002", "1.22325"), ("2024-03-05 08:00:01.100Z", "1.22320", "1.2233")]
    meta2, _ = ex.ingest_zip(_zip(tmp_path / "Exness_EURUSD_2024_03.zip", noisy), tmp_path / "out")
    # trailing-zero text ("1.22320") is NOT recoverable byte-for-byte: the audit must say so, not hide it
    assert meta2["roundtrip_mismatch"]["bid"] == 1 and meta2["status"] == "FAIL"


def test_roundtrip_detects_altered_stored_values() -> None:
    original = pd.DataFrame({"Timestamp": ["2024-03-05 08:00:00.100Z"], "Bid": ["1.1"], "Ask": ["1.1001"]})
    ok = ex.roundtrip_mismatches(original, pd.Series([1709625600100]).to_numpy(), pd.Series([1.1]).to_numpy(), pd.Series([1.1001]).to_numpy())
    assert ok == {"ts": 0, "bid": 0, "ask": 0}
    bad = ex.roundtrip_mismatches(original, pd.Series([1709625600101]).to_numpy(), pd.Series([1.2]).to_numpy(), pd.Series([1.1001]).to_numpy())
    assert bad == {"ts": 1, "bid": 1, "ask": 0}


def test_same_second_ticks_keep_source_order_and_tie_stats(tmp_path: Path) -> None:
    rows = [("2016-01-05 08:00:00.000Z", "1.1000", "1.1001"), ("2016-01-05 08:00:00.000Z", "1.1002", "1.1003"),
            ("2016-01-05 08:00:00.000Z", "1.1001", "1.1002"), ("2016-01-05 08:00:01.000Z", "1.1", "1.1001")]
    meta, _ = ex.ingest_zip(_zip(tmp_path / "Exness_EURUSD_2016_01.zip", rows), tmp_path / "out")
    df = _flags(tmp_path / "out", ym="2016-01")
    assert (meta["ts_tie_rows"], meta["max_rows_per_ts"], meta["ts_distinct"]) == (2, 3, 2)
    assert list(df["seq"]) == [0, 1, 2, 3] and list(df["bid_raw"]) == [1.1, 1.1002, 1.1001, 1.1]
    assert meta["flag_counts"]["non_monotonic"] == 0  # ties are not time reversals


def test_integer_price_text_style_is_detected_per_file(tmp_path: Path) -> None:
    bare = [("2024-01-02 08:00:00.100Z", "2150", "2150.25"), ("2024-01-02 08:00:01.100Z", "2151", "2151.5")]
    dot0 = [("2024-05-02 08:00:00.100Z", "2150.0", "2150.25"), ("2024-05-02 08:00:01.100Z", "2151.0", "2151.5")]
    m1, _ = ex.ingest_zip(_zip(tmp_path / "Exness_XAUUSD_2024_01.zip", bare, symbol="XAUUSD"), tmp_path / "out")
    m2, _ = ex.ingest_zip(_zip(tmp_path / "Exness_XAUUSD_2024_05.zip", dot0, symbol="XAUUSD"), tmp_path / "out")
    assert (m1["int_price_text_style"], m2["int_price_text_style"]) == ("bare", "dot0")
    assert m1["roundtrip_mismatch"] == m2["roundtrip_mismatch"] == {"ts": 0, "bid": 0, "ask": 0}
    assert pq.read_schema(tmp_path / "out" / "XAUUSD" / "2024-05.parquet").metadata[b"vektorix.int_price_text_style"] == b"dot0"


def _xau(tmp_path: Path, rows: list[tuple[str, str, str]]) -> dict[str, Any]:
    meta, _ = ex.ingest_zip(_zip(tmp_path / "Exness_XAUUSD_2024_06.zip", rows, symbol="XAUUSD"), tmp_path / "out")
    return meta


def test_single_text_style_switch_is_reconstructed_and_recorded(tmp_path: Path) -> None:
    rows = [
        ("2024-06-04 23:50:00.100Z", "2150", "2150.25"),  # bare
        ("2024-06-04 23:58:57.780Z", "2151.5", "2152"),  # bare (ask)
        ("2024-06-05 00:11:22.278Z", "2153.25", "2154.0"),  # dot0 (ask)
        ("2024-06-05 00:15:58.610Z", "2155.0", "2155.25"),  # dot0 (bid)
    ]
    meta = _xau(tmp_path, rows)
    sw = meta["int_style_switch"]
    assert meta["int_price_text_style"] == "switch" and meta["roundtrip_mismatch"] == {"ts": 0, "bid": 0, "ask": 0}
    assert meta["status"] == "WARN" and "source integer-price text format changed inside the file" in meta["reasons"]
    assert (sw["before"], sw["after"]) == ("bare", "dot0") and sw["last_row_before"] < sw["seq"] <= sw["first_row_after"]
    assert sw["basis"] == "utc_day_boundary" and sw["seq"] == 2  # first row at/after 2024-06-05 00:00 UTC
    assert pq.read_schema(tmp_path / "out" / "XAUUSD" / "2024-06.parquet").metadata[b"vektorix.int_price_text_style"] == b"switch"


def test_style_switch_without_day_boundary_uses_first_new_style_row(tmp_path: Path) -> None:
    rows = [("2024-06-05 08:00:00.100Z", "2150", "2150.25"), ("2024-06-05 09:00:00.100Z", "2151.0", "2151.5")]
    sw = _xau(tmp_path, rows)["int_style_switch"]
    assert sw["basis"] == "first_row_of_new_style" and sw["seq"] == 1


def test_two_style_switches_still_fail_honestly(tmp_path: Path) -> None:
    rows = [("2024-06-05 08:00:00.100Z", "2150", "2150.25"), ("2024-06-05 08:00:01.100Z", "2151.0", "2151.5"),
            ("2024-06-05 08:00:02.100Z", "2152", "2152.25")]  # bare -> dot0 -> bare
    meta = _xau(tmp_path, rows)
    assert meta["int_price_text_style"] == "mixed" and meta["status"] == "FAIL" and meta["int_style_switch"] is None


def test_styles_disagreeing_on_the_same_row_are_not_a_switch(tmp_path: Path) -> None:
    rows = [("2024-06-05 08:00:00.100Z", "2150", "2151.0"), ("2024-06-05 08:00:01.100Z", "2152.5", "2153.5")]
    meta = _xau(tmp_path, rows)  # bid bare and ask dot0 on one row: no row separates the two styles
    assert meta["int_price_text_style"] == "mixed" and meta["status"] == "FAIL"


def test_style_helpers() -> None:
    assert ex.combine_int_styles("none", "none") == "bare"
    assert ex.combine_int_styles("none", "dot0") == "dot0"
    assert ex.combine_int_styles("bare", "dot0") == "mixed"
    assert ex.combine_int_styles("mixed", "mixed") == "mixed"
    values = pd.Series([2150.0, 2150.25])
    assert list(ex.format_price(values, "bare")) == ["2150", "2150.25"]
    assert list(ex.format_price(values, "dot0")) == ["2150.0", "2150.25"]
