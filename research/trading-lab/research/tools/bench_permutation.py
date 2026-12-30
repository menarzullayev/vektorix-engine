"""Benchmark of the synthetic permutation workload: timing, memory, parallel scaling, profile, determinism.

Usage (same commands on Windows and Linux; needs only numpy and pandas):
  python -I bench_permutation.py sysinfo
  python -I bench_permutation.py worker                 one worker, prints a JSON line
  python -I bench_permutation.py scale 1,2,4,6 [OUT.json]   N identical workers at once, BLAS threads pinned to 1
  python -I bench_permutation.py scale-unpinned 4       the same without pinning (oversubscription check)
  python -I bench_permutation.py profile                cProfile of one worker, top functions

The workload is fixed: permutation_registry_sim, world null_garch, 104 weeks, 1 dataset, 12 permutations, seed 4242
(3 synthetic instruments, 60 trials, all 6 block lengths). Every worker uses the SAME seed, so every worker on every
machine must report the same `digest`; a different digest means the platform changes the numbers.
It reads no market data and writes nothing except the optional OUT.json. Run it on an otherwise idle machine.
"""

from __future__ import annotations

import cProfile
import hashlib
import json
import os
import platform
import pstats
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORLD, WEEKS, DATASETS, PERMS, SEED = "null_garch", 104, 1, 12, 4242
PIN = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")


def peak_rss_mb() -> float:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]

        c = Counters()
        c.cb = ctypes.sizeof(c)
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
        return c.PeakWorkingSetSize / 1e6
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e3  # kilobytes on Linux


def workload() -> dict:
    sys.path.insert(0, str(HERE))
    import numpy as np
    import permutation_registry_sim as sim

    rng = np.random.default_rng([SEED, WEEKS, PERMS])
    series = [sim.make(WORLD, WEEKS, rng) for _ in range(3)]
    base = [{1: r, 5: sim.agg(r, 5)} for r in series]
    stats = [max(sim.group_stat(sim.agg(b[1], sim.TF_MIN[tf]), tf) for b in base) for tf in sim.TFS]
    for _ in range(PERMS):
        for b in base:
            for res, blk, tfs in sim.BLOCKS.values():
                q = sim.permute(b[res], WEEKS, blk, rng)
                stats.extend(sim.group_stat(sim.agg(q, sim.TF_MIN[tf] // res), tf) for tf in tfs)
    arr = np.asarray(stats)
    return {"digest": hashlib.sha256(np.round(arr, 9).tobytes()).hexdigest()[:16], "digest_6dp": hashlib.sha256(np.round(arr, 6).tobytes()).hexdigest()[:16],
            "values": int(arr.size), "checksum": float(np.round(arr.sum(), 9))}


def worker() -> dict:
    w0, c0 = time.perf_counter(), time.process_time()
    res = workload()
    res.update({"wall_s": round(time.perf_counter() - w0, 2), "cpu_s": round(time.process_time() - c0, 2), "peak_rss_mb": round(peak_rss_mb(), 1)})
    return res


def sysinfo() -> dict:
    import numpy
    import pandas

    info = {"platform": platform.platform(), "machine": platform.machine(), "processor": platform.processor(), "logical_cpus": os.cpu_count(),
            "python": sys.version.split()[0], "numpy": numpy.__version__, "pandas": pandas.__version__, "pinned_env": {k: os.environ.get(k) for k in PIN}}
    if os.name != "nt":
        for name, cmd in (("lscpu", "lscpu | grep -E 'Model name|Socket|Core|Thread|^CPU\\(s\\)|MHz|NUMA node\\(s\\)'"), ("mem", "free -g | head -2"),
                          ("disk", "lsblk -d -o NAME,ROTA,SIZE,MODEL | head -8"), ("load", "uptime")):
            info[name] = subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip().splitlines()
    return info


def scale(counts: list[int], pinned: bool) -> list[dict]:
    env = dict(os.environ)
    if pinned:
        env.update(dict.fromkeys(PIN, "1"))
    rows = []
    for n in counts:
        t0 = time.perf_counter()
        flags = os.environ.get("VXBENCH_PYFLAGS", "-I").split()  # set to "" where numpy lives in the user site-packages
        procs = [subprocess.Popen([sys.executable, *flags, str(Path(__file__).resolve()), "worker"], stdout=subprocess.PIPE, text=True, env=env) for _ in range(n)]
        outs = [json.loads(p.communicate()[0].strip().splitlines()[-1]) for p in procs]
        wall = time.perf_counter() - t0
        single = rows[0]["mean_worker_wall_s"] if rows else None
        row = {"workers": n, "pinned": pinned, "total_wall_s": round(wall, 2), "mean_worker_wall_s": round(sum(o["wall_s"] for o in outs) / n, 2),
               "sum_cpu_s": round(sum(o["cpu_s"] for o in outs), 2), "cpu_over_wall": round(sum(o["cpu_s"] for o in outs) / (n * max(o["wall_s"] for o in outs)), 2),
               "max_peak_rss_mb": max(o["peak_rss_mb"] for o in outs), "workloads_per_hour": round(n * 3600 / wall, 1), "digests": sorted({o["digest"] for o in outs})}
        row["efficiency_vs_1_worker"] = round(single / row["mean_worker_wall_s"], 2) if single else 1.0
        rows.append(row)
        print(json.dumps(row), flush=True)
    return rows


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "worker"
    if mode == "worker":
        print(json.dumps(worker()))
    elif mode == "sysinfo":
        print(json.dumps(sysinfo(), indent=1))
    elif mode in ("scale", "scale-unpinned"):
        rows = scale([int(x) for x in sys.argv[2].split(",")], pinned=mode == "scale")
        if len(sys.argv) > 3:
            Path(sys.argv[3]).write_text(json.dumps({"sysinfo": sysinfo(), "workload": [WORLD, WEEKS, DATASETS, PERMS, SEED], "rows": rows}, indent=1), encoding="utf-8")
    elif mode == "profile":
        prof = cProfile.Profile()
        prof.enable()
        workload()
        prof.disable()
        pstats.Stats(prof).sort_stats("cumulative").print_stats(14)


if __name__ == "__main__":
    main()
