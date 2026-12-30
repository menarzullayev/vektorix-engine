"""Synthetic check of the permutation schemes proposed in PERMUTATION_PROTOCOL.md. No market data, no strategy code.

Usage: python -I permutation_scheme_sim.py OUT.json [DATASETS] [PERMUTATIONS]

Question: when the WHOLE search (60 rules) is rerun on every permuted series and the statistic is the best
annualised Sharpe, does the test keep its nominal false-positive rate on series without predictability, and does
it detect an injected edge? Three block lengths are compared: one H1 bar, one day (24 bars), one week (120 bars);
blocks are exchanged only with blocks at the same position in the week (bar) or the same weekday (day).

Synthetic worlds (H1 bars, 24x5 week, hour-of-week volatility profile in all of them):
  null_iid        independent returns
  null_garch      GARCH(1,1) volatility clustering (alpha 0.10, beta 0.88), no predictability of the sign
  alpha_ar03/06   null_garch plus AR(1) in returns with coefficient 0.03 / 0.06  (injected momentum)
The 60 rules are moving-average crossovers on the log price (trend following, like the search under study).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

WEEK = 120  # H1 bars in a 24x5 week
WEEKS = 104  # two years per synthetic series
N = WEEK * WEEKS
ANNUAL = np.sqrt(WEEK * 52)
FAST = (2, 4, 8, 12, 24, 48)
SLOW = (12, 24, 48, 72, 96, 120, 168, 240, 360, 480)
RULES = [(f, s) for f in FAST for s in SLOW if f < s][:60]


def season() -> np.ndarray:
    h = np.arange(WEEK) % 24
    return 0.6 + 0.8 * np.exp(-((h - 14) ** 2) / 18.0)  # busier in the London/New York overlap


def make(world: str, rng: np.random.Generator) -> np.ndarray:
    z = rng.standard_normal(N)
    prof = np.tile(season(), WEEKS)
    if world == "null_iid":
        return 0.001 * prof * z
    a, b = 0.10, 0.88
    h = np.empty(N)
    e = np.empty(N)
    h[0] = 1.0
    e[0] = z[0]
    for t in range(1, N):
        h[t] = (1 - a - b) + a * e[t - 1] ** 2 + b * h[t - 1]
        e[t] = np.sqrt(h[t]) * z[t]
    r = 0.001 * prof * e
    phi = {"null_garch": 0.0, "alpha_ar03": 0.03, "alpha_ar06": 0.06}[world]
    if phi:
        out = np.empty(N)
        out[0] = r[0]
        for t in range(1, N):
            out[t] = phi * out[t - 1] + r[t]
        return out
    return r


def best_sharpe(r: np.ndarray) -> float:
    c = np.concatenate(([0.0], np.cumsum(np.cumsum(r))))  # prefix sums of the log price
    best = -np.inf
    idx = np.arange(N)
    for f, s in RULES:
        lo_f, lo_s = np.maximum(idx + 1 - f, 0), np.maximum(idx + 1 - s, 0)
        ma_f = (c[idx + 1] - c[lo_f]) / (idx + 1 - lo_f)
        ma_s = (c[idx + 1] - c[lo_s]) / (idx + 1 - lo_s)
        pos = np.sign(ma_f - ma_s)
        pnl = pos[s:-1] * r[s + 1:]  # position decided on bar t is held over bar t+1
        sd = pnl.std()
        if sd > 0:
            best = max(best, float(pnl.mean() / sd * ANNUAL))
    return best


def permute(r: np.ndarray, block: int, rng: np.random.Generator) -> np.ndarray:
    """Exchange blocks of `block` bars only among blocks that start at the same position in the week."""
    m = r.reshape(WEEKS, WEEK // block, block)
    out = np.empty_like(m)
    for j in range(m.shape[1]):
        out[:, j, :] = m[rng.permutation(WEEKS), j, :]
    return out.reshape(N)


def acf(x: np.ndarray, lag: int) -> float:
    x = x - x.mean()
    return float((x[lag:] * x[:-lag]).sum() / (x * x).sum())


def main() -> None:
    out = Path(sys.argv[1])
    datasets = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    perms = int(sys.argv[3]) if len(sys.argv) > 3 else 99
    rng = np.random.default_rng(20261115)
    t0 = time.perf_counter()
    best_sharpe(make("null_iid", rng))
    per_eval = time.perf_counter() - t0
    result: dict = {"bars_per_series": N, "rules": len(RULES), "datasets": datasets, "permutations": perms, "seconds_per_search_first_call": round(per_eval, 4), "worlds": {}}
    for world in ("null_iid", "null_garch", "alpha_ar03", "alpha_ar06"):
        series = [make(world, rng) for _ in range(datasets)]
        obs = np.array([best_sharpe(r) for r in series])
        w: dict = {"observed_best_sharpe_median": round(float(np.median(obs)), 3),
                   "acf_returns_lag1": round(float(np.mean([acf(r, 1) for r in series[:50]])), 4),
                   "acf_abs_returns_lag1": round(float(np.mean([acf(np.abs(r), 1) for r in series[:50]])), 4),
                   "acf_abs_returns_lag24": round(float(np.mean([acf(np.abs(r), 24) for r in series[:50]])), 4), "blocks": {}}
        for name, block in (("H1_bar", 1), ("day_24_bars", 24), ("week_120_bars", 120)):
            p = np.empty(datasets)
            keep1, keepabs1, keepabs24, null_med = [], [], [], []
            for i, r in enumerate(series):
                null = np.empty(perms)
                for k in range(perms):
                    q = permute(r, block, rng)
                    null[k] = best_sharpe(q)
                    if i < 20 and k == 0:
                        keep1.append(acf(q, 1))
                        keepabs1.append(acf(np.abs(q), 1))
                        keepabs24.append(acf(np.abs(q), 24))
                p[i] = (1 + (null >= obs[i]).sum()) / (perms + 1)
                null_med.append(np.median(null))
            w["blocks"][name] = {"reject_at_0.05": round(float((p <= 0.05).mean()), 3), "reject_at_0.10": round(float((p <= 0.10).mean()), 3),
                                 "p_median": round(float(np.median(p)), 3), "null_best_sharpe_median": round(float(np.median(null_med)), 3),
                                 "after_permutation_acf_returns_lag1": round(float(np.mean(keep1)), 4),
                                 "after_permutation_acf_abs_lag1": round(float(np.mean(keepabs1)), 4), "after_permutation_acf_abs_lag24": round(float(np.mean(keepabs24)), 4)}
            print(world, name, w["blocks"][name], flush=True)
        result["worlds"][world] = w
    result["elapsed_seconds"] = round(time.perf_counter() - t0, 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("done", result["elapsed_seconds"], "s")


if __name__ == "__main__":
    main()
