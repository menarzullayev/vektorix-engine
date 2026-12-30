"""Re-run old trials on the old, unchanged engine with only the D1 bar faults corrected (audit 2026-12-30).

Not a new trial: rule, parameters, period and costs are those of the registered trial. Two corrections:
  troika  weekend quotes before Sunday 17:00 New York belong to the Monday bar; the old clock gave that
          last hour (winter Sunday openings) a D1 bar of its own
  f4      a day cut short by a holiday closure keeps its own D1 bar (specification V3-10)
``--control`` changes nothing and must reproduce the stored decision log hash.

``--engine`` is a checkout of the frozen engine (commit 84d0cde); it is imported, never written to.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import runpy
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

DAY = 86_400_000
TROIKA = [f"T-TROIKA-D1X8-{tp}-{s}" for s in ("EURUSD", "GBPUSD") for tp in ("TP1", "TP3")]
F4 = [f"F4-{s}-N{n}" for s in ("EURUSD", "GBPUSD", "XAUUSD") for n in (10, 20, 60)]
# the acceptance view first, then the soft view, the hard stress view (G3) and the policy view (G6)
VIEWS1 = ["SS06A.SWAPCUR", "BASE.SWAPCUR", "SS06B.SWAPCUR", "SS06A.SWAPCUR.P2"]
VIEWS2 = ["SS06A.W1.G90", "V2S0.SWAPCUR.G90", "SS06B.W1.G90", "SS06A.W1.G90.P2"]


def join_weekend(clock: np.ndarray) -> np.ndarray:
    """NY-close server clock with Saturday and Sunday stamps moved to Monday 00:00 (no-op on Monday..Friday)."""
    day = clock // DAY
    weekday = (day + 3) % 7  # 1970-01-01 was a Thursday
    return np.where(weekday >= 5, (day + 7 - weekday) * DAY, clock)


def child(kind: str, engine: Path, argv: list[str]) -> None:
    sys.path.insert(0, str(engine))
    if kind == "troika":
        from vektorix.backtest import trials  # type: ignore[attr-defined,unused-ignore]

        clock = trials.ny_close_clock
        trials.ny_close_clock = lambda ts: join_weekend(clock(ts))
    elif kind == "f4":
        from vektorix.backtest import family_trials as ft  # type: ignore[attr-defined,unused-ignore]

        table = ft.build_days
        ft.build_days = lambda family, months, closures, symbol: table(family, months, (), symbol)
    script = engine / "scripts" / ("trial_run.py" if argv[argv.index("--trial") + 1][0] == "T" else "family_trial_run.py")
    sys.argv = [str(script), *argv]
    runpy.run_path(str(script), run_name="__main__")


def command(manifest: Path, name: str, root: Path, out: Path) -> list[str]:
    """Arguments of the stored job, with the server paths replaced by the local ones."""
    jobs = json.loads(manifest.read_text(encoding="utf-8"))["jobs"]
    argv = next(j["argv"] for j in jobs if j["name"] == name)
    argv = argv[next(i for i, a in enumerate(argv) if a.endswith(".py")) + 1 :]
    local = {
        "TRIAL_REGISTRY.json": "research/TRIAL_REGISTRY.json", "TRIAL_REGISTRY_v3.json": "research/TRIAL_REGISTRY_v3.json",
        "gaps_catalog.json": "data/reports/gaps_catalog.json", "gaps_catalog_v3_1.json": "data/reports/gaps_catalog_v3_1.json",
        "exness": "data/curated/exness", "EXNESS_BROKER_SPEC.json": "research/EXNESS_BROKER_SPEC.json",
    }  # fmt: skip
    res = []
    for a in argv:
        base = a.rsplit("/", 1)[-1]
        if a == "{out0}":
            a = str(out / f"{name}.json")
        elif a.startswith("/"):
            hits = [root / local[base]] if base in local else sorted((root / "data").glob(f"**/{base}"))
            if not hits or not hits[0].exists():
                raise FileNotFoundError(f"no local copy of {a}")
            a = str(hits[0])
        res.append(a)
    return res


def free_gb() -> float:
    """Free physical memory (Windows; other systems are not throttled)."""
    if sys.platform != "win32":
        return 1e9
    buf = (ctypes.c_uint64 * 8)()
    ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint32))[0] = 64  # MEMORYSTATUSEX.dwLength
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(buf))
    return float(buf[2]) / 2**30


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=("troika", "f4"), required=True)
    ap.add_argument("--control", action="store_true")
    ap.add_argument("--engine", type=Path, required=True)
    ap.add_argument("--root", type=Path, required=True, help="trading workspace")
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--views", nargs="*")
    ap.add_argument("--trials", nargs="*")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--min-free-gb", type=float, default=7.0)
    arg = ap.parse_args()
    arg.out.mkdir(parents=True, exist_ok=True)
    trials = arg.trials or (TROIKA if arg.kind == "troika" else F4)
    names = [f"{t}.reference.{v}" for v in arg.views or (VIEWS1 if arg.kind == "troika" else VIEWS2) for t in trials]
    stored = [n for n in names if (arg.out / f"{n}.json").exists()]
    names = [n for n in names if n not in stored]
    print(f"{len(stored)} already done, {len(names)} to run", flush=True)
    t0, done, gate = time.monotonic(), 0, threading.Lock()

    def one(name: str) -> None:
        nonlocal done
        with gate:  # one start at a time, and only with room for a whole job (peak about 3 GB, gold 4 GB)
            while free_gb() < arg.min_free_gb:
                time.sleep(10)
            time.sleep(12)  # let the job before allocate its ticks
        argv = command(arg.manifest, name, arg.root, arg.out)
        mode = "none" if arg.control else arg.kind
        p = subprocess.run([sys.executable, __file__, "--child", mode, str(arg.engine), *argv], capture_output=True, text=True)
        done += 1
        el = time.monotonic() - t0
        state = "ok" if p.returncode == 0 else f"FAILED {p.stderr[-600:]}{p.stdout[-300:]}"
        print(f"Progress: {done}/{len(names)} ({100 * done / len(names):.0f}%) {el:.0f}s ETA {el / done * (len(names) - done):.0f}s {name} {state}", flush=True)

    with ThreadPoolExecutor(arg.workers) as pool:
        list(pool.map(one, names))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        child(sys.argv[2], Path(sys.argv[3]), sys.argv[4:])
    else:
        main()
