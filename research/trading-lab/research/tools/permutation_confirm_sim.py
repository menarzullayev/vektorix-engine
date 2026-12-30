"""CONFIRMATION run for PERMUTATION_PROTOCOL.md: one pre-selected block configuration, fresh seeds, daily Sharpe.

Usage:
  python permutation_confirm_sim.py OUT.json WORLD WEEKS DATASETS PERMUTATIONS SEED BLOCKS CORR
    BLOCKS  four block names for the signal timeframes M15,H1,H4,D1, e.g. "M15,H1,H4,D1"
    CORR    none   three independent instruments (the registry mirror)
            indep  instruments 1 and 2 share a common factor (rho 0.7); each instrument permuted on its own
            joint  the same, but all three instruments get the SAME permutation in every repetition
  python permutation_confirm_sim.py --driver JOBS.json WORKERS      runs the jobs with a process pool, skips finished ones

Differences from the screening study (permutation_registry_sim.py), all decided before this run (D-055):
  * statistic: annualised Sharpe of DAILY net returns for every trial, T = max over the 60 trials;
  * 999 permutations, seeds 301 and up, new synthetic series;
  * only the configuration chosen by the pre-stated rule is evaluated; nothing is selected here.
No market data and none of the project's strategy code. Rule sets, worlds and registry composition are imported
unchanged from permutation_registry_sim.py.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import permutation_registry_sim as sim  # noqa: E402

RHO = 0.7
DAYS_PER_YEAR = 260


def sharpe_daily(pos: np.ndarray, x: np.ndarray, ann: float) -> float:
    """Annualised Sharpe of daily sums of the trial's bar returns. ``ann`` identifies the bar frequency."""
    per_day = round(ann * ann / DAYS_PER_YEAR)
    pnl = pos[:-1] * x[1:]
    pad = (-len(pnl)) % per_day
    daily = np.concatenate((np.zeros(pad), pnl)).reshape(-1, per_day).sum(axis=1)
    sd = daily.std()
    return float(daily.mean() / sd * np.sqrt(DAYS_PER_YEAR)) if sd > 0 else -np.inf


sim.sharpe = sharpe_daily  # the group functions look the name up at call time


def make_instruments(world: str, weeks: int, corr: str, rng: np.random.Generator) -> list[np.ndarray]:
    own = [sim.make(world, weeks, rng) for _ in range(3)]
    if corr == "none":
        return own
    common = sim.make("null_iid" if world == "null_iid" else "null_garch", weeks, rng)
    a, b = np.sqrt(RHO), np.sqrt(1.0 - RHO)
    return [a * common + b * own[0], a * common + b * own[1], own[2]]  # any injected drift in 1 and 2 is scaled by b


def permute_with(a: np.ndarray, weeks: int, block: int, idx: np.ndarray) -> np.ndarray:
    m = a.reshape(weeks, -1, block)
    return np.take_along_axis(m, idx[:, :, None], axis=0).reshape(-1)


def run(out: Path, world: str, weeks: int, datasets: int, perms: int, seed: int, blocks: tuple[str, ...], corr: str) -> None:
    rng = np.random.default_rng([seed, weeks, perms, sum(map(ord, world)), sum(map(ord, corr))])
    by_block: dict[str, list[str]] = {}
    for tf, b in zip(sim.TFS, blocks, strict=True):
        assert b in sim.CANDS[tf], (tf, b)
        by_block.setdefault(b, []).append(tf)
    t0 = time.perf_counter()
    p_values, t_obs_all, winners = [], [], []
    for _ in range(datasets):
        series = make_instruments(world, weeks, corr, rng)
        base = [{1: r, 5: sim.agg(r, 5)} for r in series]
        obs = {tf: max(sim.group_stat(sim.agg(b[1], sim.TF_MIN[tf]), tf) for b in base) for tf in sim.TFS}
        t_obs = max(obs.values())
        t_null = np.full(perms, -np.inf)
        for k in range(perms):
            for name, tfs in by_block.items():
                res, blk, _ = sim.BLOCKS[name]
                slots = WEEK_SLOTS[res] // blk
                shared = rng.random((weeks, slots)).argsort(axis=0) if corr == "joint" else None
                for b in base:
                    idx = shared if shared is not None else rng.random((weeks, slots)).argsort(axis=0)
                    q = permute_with(b[res], weeks, blk, idx)
                    for tf in tfs:
                        v = sim.group_stat(sim.agg(q, sim.TF_MIN[tf] // res), tf)
                        if v > t_null[k]:
                            t_null[k] = v
        p_values.append((1 + int((t_null >= t_obs).sum())) / (perms + 1))
        t_obs_all.append(t_obs)
        winners.append(max(obs, key=lambda tf: obs[tf]))
    p = np.array(p_values)
    res_out = {"stage": "confirmation", "statistic": "daily Sharpe", "world": world, "weeks": weeks, "datasets": datasets, "permutations": perms, "seed": seed,
               "blocks": dict(zip(sim.TFS, blocks, strict=True)), "corr": corr, "rho": RHO if corr != "none" else 0.0,
               "reject_0.05": round(float((p <= 0.05).mean()), 4), "reject_0.10": round(float((p <= 0.10).mean()), 4),
               "observed_T_median": round(float(np.median(t_obs_all)), 3), "group_holding_max": {tf: winners.count(tf) for tf in sim.TFS},
               "p_values": [round(float(v), 6) for v in p], "elapsed_seconds": round(time.perf_counter() - t0, 1)}
    res_out["result_sha256"] = hashlib.sha256(json.dumps(res_out, sort_keys=True).encode()).hexdigest()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(res_out, indent=1), encoding="utf-8")
    tmp.replace(out)


WEEK_SLOTS = {1: sim.WEEK1, 5: sim.WEEK1 // 5}


def driver(jobs_file: Path, workers: int) -> None:
    jobs = json.loads(jobs_file.read_text(encoding="utf-8"))
    env = {**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
    pending = [j for j in jobs if not Path(j["out"]).exists()]
    print(f"jobs {len(jobs)}, already done {len(jobs) - len(pending)}, workers {workers}", flush=True)
    running: list[tuple[subprocess.Popen[bytes], dict[str, object]]] = []
    done = 0
    while pending or running:
        while pending and len(running) < workers:
            j = pending.pop(0)
            cmd = [sys.executable, str(Path(__file__).resolve()), j["out"], j["world"], str(j["weeks"]), str(j["datasets"]), str(j["perms"]), str(j["seed"]), j["blocks"], j["corr"]]
            running.append((subprocess.Popen(cmd, env=env), j))
        time.sleep(5)
        still = []
        for proc, j in running:
            code = proc.poll()
            if code is None:
                still.append((proc, j))
            else:
                done += 1
                print(f"{time.strftime('%H:%M:%S')} finished {done} ({'ok' if code == 0 else 'FAILED ' + str(code)}): {Path(str(j['out'])).name}", flush=True)
        running = still
    print("ALL_JOBS_DONE", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "--driver":
        driver(Path(sys.argv[2]), int(sys.argv[3]))
    else:
        run(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6]), tuple(sys.argv[7].split(",")), sys.argv[8])
