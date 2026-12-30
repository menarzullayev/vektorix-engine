"""Benchmark: N scripted variants in ONE tick replay against N separate replays (the reference).

Usage:
  python scripts/bench_multi_replay.py TK_FILE VARIANTS MODE            MODE = solo | combined ; prints one JSON line
  python scripts/bench_multi_replay.py TK_FILE VARIANTS MODE --workers W   W identical processes at once

TK_FILE is a Gate 2 ``.tk`` tick file of a 5-digit instrument. The scripted orders are not a strategy.
The same ``digest`` in both modes means every variant got identical fills. Runs only on local files.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

try:
    from vektorix.backtest import multi_replay as mr
except ModuleNotFoundError:  # copied next to this script on a benchmark host
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import multi_replay as mr  # type: ignore[no-redef,import-not-found]

TK = np.dtype([("time_msc", "<i8"), ("bid", "<f8"), ("ask", "<f8")])


def peak_rss_mb() -> float:
    if os.name == "nt":
        return 0.0
    import resource

    return float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) / 1e3  # type: ignore[attr-defined,unused-ignore]


def one(tk: Path, variants: int, mode: str) -> dict[str, object]:
    w0, c0 = time.perf_counter(), time.process_time()
    rec = np.fromfile(tk, dtype=TK)
    ts = rec["time_msc"].copy()
    bid = np.rint(rec["bid"] * 100_000).astype(np.int64)
    ask = np.rint(rec["ask"] * 100_000).astype(np.int64)
    schedule = mr.make_variants(bid, ask, variants)
    fills, timing = (mr.run_solo if mode == "solo" else mr.run_combined)(ts, bid, ask, 5, schedule)
    return {"mode": mode, "variants": variants, "ticks": len(ts), "fills": sum(len(f) for f in fills.values()), "digest": mr.fills_digest(fills),
            "build_s": round(timing["build_s"], 2), "run_s": round(timing["run_s"], 2), "wall_s": round(time.perf_counter() - w0, 2),
            "cpu_s": round(time.process_time() - c0, 2), "peak_rss_mb": round(peak_rss_mb(), 1)}


def main() -> None:
    tk, variants, mode = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    if "--workers" not in sys.argv:
        print(json.dumps(one(tk, variants, mode)))
        return
    workers = int(sys.argv[sys.argv.index("--workers") + 1])
    env = {**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
    t0 = time.perf_counter()
    procs = [subprocess.Popen([sys.executable, str(Path(__file__).resolve()), str(tk), str(variants), mode], stdout=subprocess.PIPE, text=True, env=env)
             for _ in range(workers)]
    outs = [json.loads(p.communicate()[0].strip().splitlines()[-1]) for p in procs]
    wall = time.perf_counter() - t0
    print(json.dumps({"mode": mode, "variants": variants, "workers": workers, "total_wall_s": round(wall, 2),
                      "mean_worker_wall_s": round(sum(o["wall_s"] for o in outs) / workers, 2), "sum_cpu_s": round(sum(o["cpu_s"] for o in outs), 2),
                      "max_peak_rss_mb": max(o["peak_rss_mb"] for o in outs), "variant_replays_per_hour": round(workers * variants * 3600 / wall),
                      "digests": sorted({o["digest"] for o in outs})}))


if __name__ == "__main__":
    main()
