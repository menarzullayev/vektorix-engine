"""Dataset integrity audit: raw ZIPs <-> curated Parquet <-> manifest. Read-only, never modifies data.

Checks (all independent of the ingest code path where possible):
  1. coverage       every expected (symbol, month) 2016-01..2026-10 has ZIP + Parquet + meta
  2. row counts     CSV lines counted by streaming the ZIP (no parsing) == Parquet num_rows == meta rows_raw
  3. checksums      ZIP SHA-256 == SHA256SUMS_full.txt == meta source_sha256
  4. month bounds   ticks outside the file's own UTC month; cross-file ordering/overlap per symbol
  5. order          Parquet `seq` == 0..n-1 and `ts` non-decreasing; ties keep seq order
  6. boundary dups  identical (ts, bid, ask) tick repeated across a month boundary
  7. round trip     ingest-time CSV round-trip mismatches (from meta) must be zero

Usage: python scripts/exness_integrity.py --zip-dir ... --curated ... --out INTEGRITY_AUDIT.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

SYMBOLS = ("EURUSD", "GBPUSD", "XAUUSD")
FIRST, LAST = (2016, 1), (2026, 10)


def months() -> list[tuple[int, int]]:
    out, (y, m) = [], FIRST
    while (y, m) <= LAST:
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def csv_data_rows(zip_path: Path) -> int:
    """Independent row count: stream-decompress and count newlines (minus header)."""
    n = 0
    last = b"\n"
    with zipfile.ZipFile(zip_path) as zf, zf.open(zf.infolist()[0]) as fh:
        while chunk := fh.read(1 << 22):
            n += chunk.count(b"\n")
            last = chunk[-1:]
    if last != b"\n":
        n += 1  # file without trailing newline
    return n - 1


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


def month_bounds_ms(y: int, m: int) -> tuple[int, int]:
    start = datetime(y, m, 1, tzinfo=UTC)
    end = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=UTC)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


def audit_file(args: tuple[str, int, int, Path, Path, dict[str, str]]) -> dict[str, Any]:
    sym, y, m, zip_dir, curated, sums = args
    name = f"Exness_{sym}_{y}_{m:02d}.zip"
    zpath = zip_dir / name
    ppath = curated / sym / f"{y}-{m:02d}.parquet"
    mpath = curated / sym / f"{y}-{m:02d}.meta.json"
    r: dict[str, Any] = {"symbol": sym, "year": y, "month": m, "problems": []}
    if not (zpath.exists() and ppath.exists() and mpath.exists()):
        r["problems"].append(f"missing: zip={zpath.exists()} parquet={ppath.exists()} meta={mpath.exists()}")
        return r
    meta = json.loads(mpath.read_text(encoding="utf-8"))
    z_sha = sha256(zpath)
    r["sha_ok"] = z_sha == sums.get(name) == meta["source_sha256"]
    if not r["sha_ok"]:
        r["problems"].append("sha256 mismatch (zip / SHA256SUMS_full / meta)")
    r["csv_rows"] = csv_data_rows(zpath)
    pf = pq.ParquetFile(ppath)
    r["parquet_rows"] = int(pf.metadata.num_rows)
    r["meta_rows"] = int(meta["rows_raw"])
    if not (r["csv_rows"] == r["parquet_rows"] == r["meta_rows"]):
        r["problems"].append(f"row count: csv={r['csv_rows']} parquet={r['parquet_rows']} meta={r['meta_rows']}")
    table = pq.read_table(ppath, columns=["ts", "bid_raw", "ask_raw", "seq"])
    ts = table.column("ts").cast(pa.int64()).to_numpy()
    seq = table.column("seq").to_numpy()
    bid, ask = table.column("bid_raw").to_numpy(), table.column("ask_raw").to_numpy()
    r["seq_ok"] = bool((seq == np.arange(len(seq))).all())
    r["ts_non_decreasing"] = bool((np.diff(ts) >= 0).all())
    if not (r["seq_ok"] and r["ts_non_decreasing"]):
        r["problems"].append("order: seq not 0..n-1 or ts decreasing")
    lo, hi = month_bounds_ms(y, m)
    r["ticks_before_month"] = int((ts < lo).sum())
    r["ticks_after_month"] = int((ts >= hi).sum())
    r["first_ts"], r["last_ts"] = int(ts[0]), int(ts[-1])
    r["first_tick"] = [int(ts[0]), float(bid[0]), float(ask[0])]
    r["last_tick"] = [int(ts[-1]), float(bid[-1]), float(ask[-1])]
    r["roundtrip_mismatch"] = meta["roundtrip_mismatch"]
    if any(meta["roundtrip_mismatch"].values()):
        r["problems"].append(f"round trip mismatch {meta['roundtrip_mismatch']}")
    r["status"] = meta["status"]
    r["days_in_month"] = monthrange(y, m)[1]
    return r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip-dir", type=Path, required=True)
    ap.add_argument("--curated", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--threads", type=int, default=3)
    a = ap.parse_args()
    sums = {}
    for line in (a.zip_dir / "SHA256SUMS_full.txt").read_text(encoding="utf-8").splitlines():
        digest, _, fname = line.partition("  ")
        sums[fname.strip().lstrip("*")] = digest
    jobs = [(s, y, m, a.zip_dir, a.curated, sums) for s in SYMBOLS for y, m in months()]
    with ThreadPoolExecutor(max_workers=a.threads) as pool:
        results = list(pool.map(audit_file, jobs))

    by_sym: dict[str, list[dict[str, Any]]] = {s: [] for s in SYMBOLS}
    for r in results:
        by_sym[r["symbol"]].append(r)
    cross: list[dict[str, Any]] = []
    for sym, rs in by_sym.items():
        rs.sort(key=lambda r: (r["year"], r["month"]))
        for prev, cur in pairwise(rs):
            if "first_ts" not in prev or "first_ts" not in cur:
                continue
            item: dict[str, Any] = {"symbol": sym, "from": f"{prev['year']}-{prev['month']:02d}", "to": f"{cur['year']}-{cur['month']:02d}"}
            item["overlap"] = cur["first_ts"] < prev["last_ts"]
            item["boundary_identical_tick"] = prev["last_tick"] == cur["first_tick"]
            if item["overlap"] or item["boundary_identical_tick"]:
                cross.append(item)
    problems = [{"file": f"{r['symbol']} {r['year']}-{r['month']:02d}", "problems": r["problems"]} for r in results if r["problems"]]
    ok = [r for r in results if "csv_rows" in r]
    summary = {
        "expected_files": len(jobs),
        "audited_files": len(ok),
        "missing_files": len(jobs) - len(ok),
        "files_with_problems": len(problems),
        "csv_rows_total": sum(r["csv_rows"] for r in ok),
        "parquet_rows_total": sum(r["parquet_rows"] for r in ok),
        "row_count_mismatch_files": sum(1 for r in ok if not (r["csv_rows"] == r["parquet_rows"] == r["meta_rows"])),
        "sha256_mismatch_files": sum(1 for r in ok if not r["sha_ok"]),
        "seq_or_order_bad_files": sum(1 for r in ok if not (r["seq_ok"] and r["ts_non_decreasing"])),
        "ticks_outside_own_month": sum(r["ticks_before_month"] + r["ticks_after_month"] for r in ok),
        "roundtrip_mismatch_total": sum(sum(r["roundtrip_mismatch"].values()) for r in ok),
        "cross_file_overlaps": sum(1 for c in cross if c["overlap"]),
        "cross_file_identical_boundary_ticks": sum(1 for c in cross if c["boundary_identical_tick"]),
    }
    a.out.write_text(json.dumps({"summary": summary, "problems": problems, "cross_file": cross, "files": results}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for p in problems[:20]:
        print("PROBLEM", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
