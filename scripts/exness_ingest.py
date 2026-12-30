"""Ingest Exness monthly tick ZIPs into curated Parquet (idempotent, raw ZIPs untouched).

Usage:
    .venv/Scripts/python.exe scripts/exness_ingest.py --zip-dir D:/.../data/exness_full \
        --out D:/.../data/curated/exness --manifest D:/.../INGESTION_MANIFEST.json --workers 2

Re-running skips files whose source SHA-256 and pipeline version are unchanged.
Stops before writing if free disk would drop below --min-free-gb (default 15, D-015).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from vektorix.adapters.market_data.exness_ingest import FILE_RE, build_manifest, ingest_zip


def _work(args: tuple[Path, Path]) -> tuple[str, str, str]:
    zip_path, out = args
    try:
        meta, action = ingest_zip(zip_path, out)
    except (ValueError, OSError) as exc:  # one bad file must not hide the others
        return zip_path.name, "error", f"{type(exc).__name__}: {exc}"
    return zip_path.name, action, meta["status"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--min-free-gb", type=float, default=15.0)
    args = ap.parse_args()

    zips = sorted(p for p in args.zip_dir.glob("*.zip") if FILE_RE.match(p.name))
    args.out.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(args.out).free / 1e9
    if free_gb < args.min_free_gb:
        print(f"STOP: free disk {free_gb:.1f} GB < reserve {args.min_free_gb} GB")
        return 2
    print(f"{len(zips)} zip, bo'sh disk {free_gb:.1f} GB, workers={args.workers}", flush=True)

    counts: dict[str, int] = {}
    errors: list[str] = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, (name, action, info) in enumerate(pool.map(_work, [(z, args.out) for z in zips]), 1):
            counts[action] = counts.get(action, 0) + 1
            if action == "error":
                errors.append(f"{name}: {info}")
            if i % 10 == 0 or action == "error":
                free_gb = shutil.disk_usage(args.out).free / 1e9
                print(f"{i}/{len(zips)} {name} {action} {info} | bo'sh {free_gb:.1f} GB", flush=True)
                if free_gb < args.min_free_gb:
                    print("STOP: disk reserve reached")
                    return 3
    manifest = build_manifest(args.out, args.manifest)
    print("actions:", counts, "| status:", manifest["by_status"], "| precision:", manifest["by_ts_precision"])
    print(
        f"rows_raw={manifest['rows_raw']:,} rows_dedup={manifest['rows_dedup']:,} "
        f"zip={manifest['zip_bytes'] / 1e9:.2f}GB csv={manifest['csv_bytes'] / 1e9:.2f}GB parquet={manifest['parquet_bytes'] / 1e9:.2f}GB"
    )
    for e in errors:
        print("ERROR", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
