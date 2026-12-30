"""Third synthetic study for PERMUTATION_PROTOCOL.md: a MIXED trial registry with timeframe-dependent blocks.

Usage: python -I permutation_mixed_sim.py OUT.json WORLD WEEKS DATASETS PERMUTATIONS [SEED]

No market data and no strategy code of the project. The rule sets below are a fixed synthetic configuration,
written down before any result was seen; they are not tuned afterwards.

Registry (60 trials on one synthetic instrument):
  group H (30 trials)  H1 moving-average crossovers, fast 2..24 bars, slow 12..120 bars      -> permuted with H1 blocks
  group D (30 trials)  Donchian channel breakouts on DAILY closes, entry N in {10,20,30,40,55},
                       exit M in {5,10,15,20} with M < N, long+short and long-only (includes 20/10) -> permuted with DAY blocks
Every permutation index k builds TWO permuted series from the same original (H1 blocks, day blocks), re-evaluates
ALL trials of each group on its own series and keeps the group maxima T_H(k), T_D(k).

Combinations compared (family-wise decision "the search found something"):
  raw_max      T = max(T_H, T_D)                         p from the null of max(T_H(k), T_D(k))
  min_p        m = min(p_H, p_D), each p from its own null; p from the null of m(k) (Westfall-Young style)
  bonferroni   reject when min(p_H, p_D) <= alpha / 2
  naive_either reject when p_H <= alpha OR p_D <= alpha   (shown only as the uncorrected baseline)

Worlds (H1 bars, 24x5 week, hour-of-week volatility profile, GARCH(1,1) clustering in all):
  null          no predictability
  short_alpha   AR(1) = 0.06 in H1 returns                      (edge at a horizon shorter than a day)
  trend_alpha   hidden drift regimes, mean 10 days, 0.04 sigma  (multi-day trend)
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

WEEK, DAY = 120, 24
H_RULES = [(f, s) for f in (2, 4, 8, 12, 24) for s in (12, 24, 48, 72, 96, 120) if f < s]
H_RULES = (H_RULES + [(3, 36), (6, 60), (16, 96)])[:30]
D_RULES = [(n, m, side) for n in (10, 20, 30, 40, 55) for m in (5, 10, 15, 20) if m < n for side in ("both", "long")][:30]
assert len(H_RULES) == 30 and len(D_RULES) == 30, (len(H_RULES), len(D_RULES))
ANN_H, ANN_D = np.sqrt(WEEK * 52), np.sqrt(5 * 52)


def make(world: str, weeks: int, rng: np.random.Generator) -> np.ndarray:
    n = WEEK * weeks
    z = rng.standard_normal(n)
    h = np.arange(WEEK) % DAY
    prof = np.tile(0.6 + 0.8 * np.exp(-((h - 14) ** 2) / 18.0), weeks)
    a, b = 0.10, 0.88
    var, e = np.empty(n), np.empty(n)
    var[0], e[0] = 1.0, z[0]
    for t in range(1, n):
        var[t] = (1 - a - b) + a * e[t - 1] ** 2 + b * var[t - 1]
        e[t] = np.sqrt(var[t]) * z[t]
    if world == "trend_alpha":
        sign = np.empty(n)
        s, t = rng.choice((-1.0, 1.0)), 0
        while t < n:
            length = int(rng.geometric(1 / 240.0))
            sign[t:t + length] = s
            s, t = -s, t + length
        e = e + 0.04 * sign
    r = 0.001 * prof * e
    if world == "short_alpha":
        out = np.empty(n)
        out[0] = r[0]
        for t in range(1, n):
            out[t] = 0.06 * out[t - 1] + r[t]
        return out
    return r


def best_h(r: np.ndarray) -> float:
    n = len(r)
    c = np.concatenate(([0.0], np.cumsum(np.cumsum(r))))
    idx = np.arange(n)
    best = -np.inf
    for f, s in H_RULES:
        lo_f, lo_s = np.maximum(idx + 1 - f, 0), np.maximum(idx + 1 - s, 0)
        pos = np.sign((c[idx + 1] - c[lo_f]) / (idx + 1 - lo_f) - (c[idx + 1] - c[lo_s]) / (idx + 1 - lo_s))
        pnl = pos[s:-1] * r[s + 1:]
        sd = pnl.std()
        if sd > 0:
            best = max(best, float(pnl.mean() / sd * ANN_H))
    return best


def best_d(r: np.ndarray) -> float:
    d = r.reshape(-1, DAY).sum(axis=1)  # daily log returns
    close = np.cumsum(d)
    nd = len(d)
    hi = {w: sliding_window_view(close, w).max(axis=1) for w in (5, 10, 15, 20, 30, 40, 55)}
    lo = {w: sliding_window_view(close, w).min(axis=1) for w in (5, 10, 15, 20, 30, 40, 55)}
    best = -np.inf
    start = 55
    for n_, m_, side in D_RULES:
        # channel of the PREVIOUS w closes for day t is window ending at t-1 -> index t - w
        up = (close[start:] > hi[n_][start - n_:nd - n_]).tolist()
        dn = (close[start:] < lo[n_][start - n_:nd - n_]).tolist()
        xl = (close[start:] < lo[m_][start - m_:nd - m_]).tolist()
        xs = (close[start:] > hi[m_][start - m_:nd - m_]).tolist()
        pos = np.empty(nd - start)
        p = 0
        short_ok = side == "both"
        for i in range(nd - start):
            if p == 1 and xl[i]:
                p = 0
            elif p == -1 and xs[i]:
                p = 0
            if p == 0:
                if up[i]:
                    p = 1
                elif short_ok and dn[i]:
                    p = -1
            pos[i] = p
        pnl = pos[:-1] * d[start + 1:]  # the position decided at the close of day t is held over day t+1
        sd = pnl.std()
        if sd > 0:
            best = max(best, float(pnl.mean() / sd * ANN_D))
    return best


def permute(r: np.ndarray, weeks: int, block: int, rng: np.random.Generator) -> np.ndarray:
    m = r.reshape(weeks, WEEK // block, block)
    out = np.empty_like(m)
    for j in range(m.shape[1]):
        out[:, j, :] = m[rng.permutation(weeks), j, :]
    return out.reshape(-1)


def main() -> None:
    out, world, weeks, datasets, perms = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
    seed = int(sys.argv[6]) if len(sys.argv) > 6 else 20261115
    rng = np.random.default_rng([seed, weeks, perms, sum(map(ord, world))])
    t0 = time.perf_counter()
    rows = []
    t_perm = 0.0
    for _ in range(datasets):
        r = make(world, weeks, rng)
        th, td = best_h(r), best_d(r)
        nh, ndd = np.empty(perms), np.empty(perms)
        t1 = time.perf_counter()
        for k in range(perms):
            nh[k] = best_h(permute(r, weeks, 1, rng))
            ndd[k] = best_d(permute(r, weeks, DAY, rng))
        t_perm += time.perf_counter() - t1
        p_h = (1 + (nh >= th).sum()) / (perms + 1)
        p_d = (1 + (ndd >= td).sum()) / (perms + 1)
        p_raw = (1 + (np.maximum(nh, ndd) >= max(th, td)).sum()) / (perms + 1)
        # min-p: each permutation's own p within its group's null, then the minimum
        rank_h = (nh[None, :] >= nh[:, None]).sum(axis=1) / perms
        rank_d = (ndd[None, :] >= ndd[:, None]).sum(axis=1) / perms
        m_null = np.minimum(rank_h, rank_d)
        p_minp = (1 + (m_null <= min(p_h, p_d)).sum()) / (perms + 1)
        rows.append((p_h, p_d, p_raw, p_minp, th, td, float(np.median(nh)), float(np.median(ndd))))
    a = np.array(rows)
    res: dict = {"world": world, "weeks": weeks, "datasets": datasets, "permutations": perms, "seed": seed, "h_trials": len(H_RULES), "d_trials": len(D_RULES),
                 "observed_best_sharpe_median": {"H": round(float(np.median(a[:, 4])), 3), "D": round(float(np.median(a[:, 5])), 3)},
                 "null_best_sharpe_median": {"H": round(float(np.median(a[:, 6])), 3), "D": round(float(np.median(a[:, 7])), 3)},
                 "seconds_per_permutation_both_groups": round(t_perm / (datasets * perms), 4), "reject": {}}
    for alpha in (0.05, 0.10):
        res["reject"][str(alpha)] = {
            "group_H_alone": round(float((a[:, 0] <= alpha).mean()), 3), "group_D_alone": round(float((a[:, 1] <= alpha).mean()), 3),
            "naive_either": round(float(((a[:, 0] <= alpha) | (a[:, 1] <= alpha)).mean()), 3),
            "bonferroni": round(float((np.minimum(a[:, 0], a[:, 1]) <= alpha / 2).mean()), 3),
            "raw_max": round(float((a[:, 2] <= alpha).mean()), 3), "min_p": round(float((a[:, 3] <= alpha).mean()), 3)}
    res["elapsed_seconds"] = round(time.perf_counter() - t0, 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
