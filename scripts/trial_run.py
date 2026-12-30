"""Run one registered trial as a batch job (used through research/tools/job_runner.py).

  trial_run.py --registry R.json --curated DIR --catalog C.json --trial ID --months 2016-01:2017-03
               --cost BASE|SS06A|SS06B --swap SWAP0|SWAPCUR|SWAP2X --engine reference|nautilus --out FILE.json
               [--mode rehearsal|full] [--start-balance 10000] [--trade-from YYYY-MM] [--gold-heavy]

``--mode rehearsal`` (default) stores NO outcome of any trade: tick and bar counts, run time, peak memory, how many
events of each KIND occurred, the reasons of skipped and cancelled orders, a digest of the full decision log (so two
engines can be compared without reading it) and the error, if any. It is the mode for technical rehearsals.
``--mode full`` additionally writes the decision log next to the JSON file (``.events.csv.gz``, ``.bars.csv.gz``,
``.costs.csv.gz``). It must be used only for runs that the readiness checklist allows.
Neither mode computes a performance figure: metrics belong to a later, separate reporting step.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import time
import traceback
from collections import Counter
from pathlib import Path
from typing import Any

from vektorix.backtest import trials

OUTCOME_FREE_KINDS = ("SKIP", "CANCEL")  # only for these kinds is the reason kept in rehearsal mode


def cell(v: Any) -> str:
    if isinstance(v, float):
        return "nan" if math.isnan(v) else f"{v:.6f}"
    if v is None:
        return ""
    return str(v)


def rows(items: list[tuple[Any, ...]]) -> list[str]:
    return [",".join(cell(v) for v in r) for r in items]


def peak_memory_mb() -> float | None:
    """Peak resident memory of this process, or None when it cannot be measured."""
    if os.name == "nt":  # not sys.platform: the type checker would then mark the other branch unreachable
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return None
        return round(float(counters.PeakWorkingSetSize) / 1e6, 1)
    import resource

    usage = resource.getrusage(resource.RUSAGE_SELF)  # type: ignore[attr-defined,unused-ignore]
    return round(float(usage.ru_maxrss) / 1024, 1)  # Linux reports kilobytes


SAFE_WINDOW = "tier_b_stress"


def check_window(windows: dict[str, str], window: str, confirm: str | None, first: str, last: str, trade_from: str | None) -> None:
    """Refuse a run whose trading months are not inside the named data window of the trial registry.

    The registry separates in-sample, out-of-sample and hold-out months, and opening the later ones is a recorded,
    one-time decision. A run can therefore touch only the window it names; every window except the tier B stress
    period must be named twice (``--window X --confirm-window X``) so that it cannot be reached by a typo or by a
    default. Warm-up months before ``--trade-from`` may precede the window; no month may follow it.
    """
    if window not in windows or window == "tier":
        raise SystemExit(f"--window {window}: not a data window of the registry ({sorted(k for k in windows if k != 'tier')})")
    lo, hi = windows[window].split(" ")[0].split("..")
    start = trade_from or first
    if not (lo <= start <= hi and lo <= last <= hi and first <= start):
        raise SystemExit(f"REFUSED: trading months {start}..{last} are not inside window {window} ({lo}..{hi})")
    if window != SAFE_WINDOW and confirm != window:
        raise SystemExit(f"REFUSED: window {window} needs --confirm-window {window} (a decision of the user, see the registry rules)")


def main() -> None:
    ap = argparse.ArgumentParser()
    for name in ("registry", "curated", "catalog", "trial", "months", "cost", "swap", "engine", "out"):
        ap.add_argument(f"--{name}", required=True)
    ap.add_argument("--mode", default="rehearsal", choices=("rehearsal", "full"))
    ap.add_argument("--start-balance", type=float, default=10_000.0)
    ap.add_argument("--trade-from", default=None)
    ap.add_argument("--gold-heavy", action="store_true")
    ap.add_argument("--window", default=SAFE_WINDOW)
    ap.add_argument("--policy", default="P0", choices=("P0", "P1", "P2", "P3"))
    ap.add_argument("--broker-spec", default=None, help="EXNESS_BROKER_SPEC.json; mandatory outside the tier B window")
    ap.add_argument("--confirm-window", default=None)
    a = ap.parse_args()

    first, last = a.months.split(":")
    windows = json.loads(Path(a.registry).read_text(encoding="utf-8"))["windows"]
    check_window(windows, a.window, a.confirm_window, first, last, a.trade_from)
    bounds = windows[a.window].split(" ")[0].split("..")
    if a.window != SAFE_WINDOW and not a.broker_spec:
        raise SystemExit("REFUSED: --broker-spec is mandatory outside the tier B window (SS-05)")
    registry = trials.load_registry(Path(a.registry))
    res = trials.resolve(registry[a.trial])
    months = trials.month_range(first, last)
    out: dict[str, Any] = {"trial": a.trial, "param_hash": registry[a.trial].get("param_hash"), "strategy": res.strategy, "symbol": res.symbol, "tf": res.tf,
                           "months": [first, last], "window": a.window, "policy": a.policy, "gold_heavy": bool(a.gold_heavy), "trade_from": a.trade_from, "cost": a.cost, "swap": a.swap, "engine": a.engine, "mode": a.mode, "start_balance": a.start_balance,
                           "registry_sha256": hashlib.sha256(Path(a.registry).read_bytes()).hexdigest(), "error": None}
    t0 = time.perf_counter()
    log = None
    try:
        log, facts = trials.run_trial(res, Path(a.curated), Path(a.catalog), months, a.cost, a.swap, a.engine, a.start_balance, a.gold_heavy, a.trade_from,
                                      window=(bounds[0], bounds[1]), policy=a.policy,
                                      broker_spec=Path(a.broker_spec) if a.broker_spec else None)
        out |= facts
    except Exception as exc:  # the error is the result of a rehearsal; it is stored, not hidden
        out["error"] = f"{type(exc).__name__}: {exc}"
        out["traceback_tail"] = traceback.format_exc().strip().splitlines()[-6:]
    out["seconds"] = round(time.perf_counter() - t0, 1)
    out["peak_memory_mb"] = peak_memory_mb()
    if log is not None:
        events, bars, cost_rows = rows(log.events), rows(log.bars), rows(getattr(log, "costs", []))
        out["bars"] = len(bars)
        out["events_by_kind"] = dict(Counter(e[2] for e in log.events))
        out["reasons_of_skips_and_cancels"] = dict(Counter(f"{e[2]}:{e[7]}" for e in log.events if e[2] in OUTCOME_FREE_KINDS))
        out["log_sha256"] = hashlib.sha256("\n".join([*events, "#", *bars, "#", *cost_rows]).encode()).hexdigest()
        if a.mode == "full":
            base = Path(a.out).with_suffix("")
            base.parent.mkdir(parents=True, exist_ok=True)
            out["log_files"] = {}
            for tag, lines in (("events", events), ("bars", bars), ("costs", cost_rows)):
                with gzip.open(f"{base}.{tag}.csv.gz", "wt", encoding="ascii", newline="\n") as fh:
                    fh.write("\n".join(lines) + "\n")
                # the files have no header row: the columns are the Log contract of the strategy's reference module
                out["log_files"][tag] = {"file": f"{base.name}.{tag}.csv.gz", "rows": len(lines),
                                         "sha256_of_rows": hashlib.sha256("\n".join(lines).encode()).hexdigest()}
    path = Path(a.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1), encoding="utf-8")
    tmp.replace(path)
    print(f"{a.trial} {a.engine} {a.cost}/{a.swap}: {out['seconds']} s, error={out['error']}")
    raise SystemExit(1 if out["error"] else 0)


if __name__ == "__main__":
    main()
