"""Second synthetic study for PERMUTATION_PROTOCOL.md: multi-day TREND alpha (the kind a Turtle-style rule lives on).

Usage: python -I permutation_trend_sim.py OUT.json WORLD WEEKS DATASETS PERMUTATIONS [SEED]

No market data and no strategy code. One world per process so that several can run side by side.

Worlds (H1 bars, 24x5 week, hour-of-week volatility profile, GARCH(1,1) volatility clustering in all):
  null        no predictability
  trend_weak  hidden drift regimes: sign +/-1 with geometric duration (mean 10 days), drift 0.02 sigma per bar
  trend_strong  same, drift 0.04 sigma per bar
The search is 60 moving-average crossovers on daily-scale windows (fast 1..10 days, slow 5..100 days); on every
permuted series ALL 60 rules are re-evaluated and the best annualised Sharpe is taken again.
Blocks compared: one H1 bar, one day, one week; exchanged only among blocks at the same position in the week.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

WEEK = 120
FAST = (24, 48, 72, 120, 168, 240)
SLOW = (120, 240, 360, 480, 720, 960, 1200, 1680, 2400, 3600)
RULES = [(f, s) for f in FAST for s in SLOW if f < s]
assert len(RULES) >= 55
ANNUAL = np.sqrt(WEEK * 52)


def make(world: str, weeks: int, rng: np.random.Generator) -> np.ndarray:
    n = WEEK * weeks
    z = rng.standard_normal(n)
    h = np.arange(WEEK) % 24
    prof = np.tile(0.6 + 0.8 * np.exp(-((h - 14) ** 2) / 18.0), weeks)
    a, b = 0.10, 0.88
    var = np.empty(n)
    e = np.empty(n)
    var[0], e[0] = 1.0, z[0]
    for t in range(1, n):
        var[t] = (1 - a - b) + a * e[t - 1] ** 2 + b * var[t - 1]
        e[t] = np.sqrt(var[t]) * z[t]
    drift = {"null": 0.0, "trend_weak": 0.02, "trend_strong": 0.04}[world]
    if drift:
        sign = np.empty(n)
        s, t = rng.choice((-1.0, 1.0)), 0
        while t < n:
            length = int(rng.geometric(1 / 240.0))
            sign[t:t + length] = s
            s, t = -s, t + length
        e = e + drift * sign
    return 0.001 * prof * e


def best_sharpe(r: np.ndarray) -> float:
    n = len(r)
    c = np.concatenate(([0.0], np.cumsum(np.cumsum(r))))
    idx = np.arange(n)
    best = -np.inf
    for f, s in RULES:
        if s >= n // 2:
            continue
        lo_f, lo_s = np.maximum(idx + 1 - f, 0), np.maximum(idx + 1 - s, 0)
        pos = np.sign((c[idx + 1] - c[lo_f]) / (idx + 1 - lo_f) - (c[idx + 1] - c[lo_s]) / (idx + 1 - lo_s))
        pnl = pos[s:-1] * r[s + 1:]
        sd = pnl.std()
        if sd > 0:
            best = max(best, float(pnl.mean() / sd * ANNUAL))
    return best


def permute(r: np.ndarray, weeks: int, block: int, rng: np.random.Generator) -> np.ndarray:
    m = r.reshape(weeks, WEEK // block, block)
    out = np.empty_like(m)
    for j in range(m.shape[1]):
        out[:, j, :] = m[rng.permutation(weeks), j, :]
    return out.reshape(-1)


def acf(x: np.ndarray, lag: int) -> float:
    x = x - x.mean()
    return float((x[lag:] * x[:-lag]).sum() / (x * x).sum())


def main() -> None:
    out, world, weeks, datasets, perms = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
    seed = int(sys.argv[6]) if len(sys.argv) > 6 else 20261115
    rng = np.random.default_rng([seed, weeks, sum(map(ord, world))])
    t0 = time.perf_counter()
    series = [make(world, weeks, rng) for _ in range(datasets)]
    obs = np.array([best_sharpe(r) for r in series])
    daily = [r.reshape(-1, 24).sum(axis=1) for r in series[:40]]
    res: dict = {"world": world, "weeks": weeks, "bars": WEEK * weeks, "rules": len(RULES), "datasets": datasets, "permutations": perms, "seed": seed,
                 "observed_best_sharpe_median": round(float(np.median(obs)), 3), "acf_daily_returns_lag1": round(float(np.mean([acf(d, 1) for d in daily])), 4),
                 "acf_abs_h1_lag1": round(float(np.mean([acf(np.abs(r), 1) for r in series[:40]])), 4), "blocks": {}}
    for name, block in (("H1_bar", 1), ("day_24_bars", 24), ("week_120_bars", 120)):
        p = np.empty(datasets)
        null_med, keep_d, keep_a = [], [], []
        for i, r in enumerate(series):
            null = np.empty(perms)
            for k in range(perms):
                q = permute(r, weeks, block, rng)
                null[k] = best_sharpe(q)
                if i < 20 and k == 0:
                    keep_d.append(acf(q.reshape(-1, 24).sum(axis=1), 1))
                    keep_a.append(acf(np.abs(q), 1))
            p[i] = (1 + (null >= obs[i]).sum()) / (perms + 1)
            null_med.append(np.median(null))
        res["blocks"][name] = {"reject_at_0.05": round(float((p <= 0.05).mean()), 3), "reject_at_0.10": round(float((p <= 0.10).mean()), 3), "p_median": round(float(np.median(p)), 3),
                               "null_best_sharpe_median": round(float(np.median(null_med)), 3), "after_acf_daily_returns_lag1": round(float(np.mean(keep_d)), 4),
                               "after_acf_abs_h1_lag1": round(float(np.mean(keep_a)), 4)}
        print(world, weeks, name, res["blocks"][name], flush=True)
    res["elapsed_seconds"] = round(time.perf_counter() - t0, 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
