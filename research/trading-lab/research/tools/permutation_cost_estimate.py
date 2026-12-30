"""Estimate the compute cost of the process-permutation test from MEASURED quantities only.

Usage: python -I permutation_cost_estimate.py CURATED_ROOT GATE2_REAL_DIR OUT.json

Measured inputs: Nautilus tick-replay speed of the Gate 2 real-month runs (ticks per second, scripted orders,
no strategy logic) and the number of IS ticks (2017-04 .. 2021-12) per instrument from the Parquet metadata.
The result is a LOWER bound: real strategies add bar building, indicators and order handling on top of the replay,
and generating each permuted tick series costs extra. Nothing is run here.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pyarrow.parquet as pq

IS_FIRST, IS_LAST = "2017-04", "2021-12"
VARIANTS_PER_INSTRUMENT = 20  # 60 pre-registered trials = 20 variants x 3 instruments


def main() -> None:
    root, gate2, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    runs = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(gate2.glob("*.result.json"))]
    rates = sorted(r["ticks"] / r["nautilus_seconds"] for r in runs if r.get("nautilus_seconds"))
    rate = rates[len(rates) // 2]
    ticks = {}
    for sym in ("EURUSD", "GBPUSD", "XAUUSD"):
        ticks[sym] = sum(pq.ParquetFile(f).metadata.num_rows for f in sorted((root / sym).glob("*.parquet")) if IS_FIRST <= f.stem <= IS_LAST)
    one = sum(ticks.values()) * VARIANTS_PER_INSTRUMENT / rate  # seconds, one core, one permutation = all 60 trials
    cores = os.cpu_count() or 1
    usable = max(1, int(cores * 0.75))
    res = {"measured_replay_runs": [{"name": r["name"], "ticks": r["ticks"], "seconds": r["nautilus_seconds"]} for r in runs],
           "median_ticks_per_second": round(rate), "is_ticks": ticks, "seconds_one_permutation_one_core": round(one),
           "logical_cores": cores, "cores_assumed_usable": usable, "by_permutations": {}}
    for n in (200, 1000, 5000):
        core_hours = one * n / 3600
        res["by_permutations"][str(n)] = {"core_hours": round(core_hours), "wall_days": round(core_hours / usable / 24, 1), "p_value_step": round(1 / (n + 1), 5)}
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
