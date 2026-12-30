"""D-015: download a sample month per instrument, store as Parquet (zstd), report sizes.

Usage:
    .venv/Scripts/python.exe scripts/dukascopy_sample.py --out <PROJECT_ROOT>/data/dukascopy \
        --months 2016-03 2024-03 --symbols EURUSD GBPUSD XAUUSD

Writes one Parquet file per symbol-month and a JSON size report used for the full-history
disk budget. Raw .bi5 bytes are counted but not kept.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from vektorix.adapters.market_data.dukascopy import (
    INSTRUMENTS,
    decode_bi5,
    fetch_hour,
    hours_in_range,
    sanity_check,
)


def month_bounds(ym: str) -> tuple[datetime, datetime]:
    y, m = (int(x) for x in ym.split("-"))
    start = datetime(y, m, 1, tzinfo=UTC)
    end = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=UTC)
    return start, end


def run(symbol: str, ym: str, out: Path, workers: int) -> dict[str, object]:
    inst = INSTRUMENTS[symbol]
    start, end = month_bounds(ym)
    hours = hours_in_range(start, end)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        payloads = list(pool.map(lambda h: fetch_hour(symbol, h), hours))
    ticks = [t for h, p in zip(hours, payloads, strict=True) for t in decode_bi5(p, h, inst.point_scale)]
    problems = sanity_check(ticks, inst)
    table = pa.table(
        {
            "ts": pa.array([t.ts_ms for t in ticks], pa.timestamp("ms", tz="UTC")),
            "bid": pa.array([t.bid for t in ticks], pa.float64()),
            "ask": pa.array([t.ask for t in ticks], pa.float64()),
            "bid_volume": pa.array([t.bid_volume for t in ticks], pa.float32()),
            "ask_volume": pa.array([t.ask_volume for t in ticks], pa.float32()),
        }
    )
    path = out / symbol / f"{ym}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path, compression="zstd")
    spreads = sorted(t.ask - t.bid for t in ticks) if ticks else [0.0]
    return {
        "symbol": symbol,
        "month": ym,
        "hours": len(hours),
        "hours_with_data": sum(1 for p in payloads if p),
        "ticks": len(ticks),
        "raw_bi5_bytes": sum(len(p) for p in payloads),
        "parquet_bytes": path.stat().st_size,
        "median_spread": spreads[len(spreads) // 2],
        "problems": problems,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--months", nargs="+", required=True)
    ap.add_argument("--symbols", nargs="+", default=list(INSTRUMENTS))
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    report = [run(s, m, args.out, args.workers) for s in args.symbols for m in args.months]
    (args.out / "sample_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for r in report:
        print(json.dumps(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
