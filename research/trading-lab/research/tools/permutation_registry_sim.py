"""Fourth synthetic study for PERMUTATION_PROTOCOL.md: the REAL composition of TRIAL_REGISTRY.json.

Usage: python -I permutation_registry_sim.py OUT.json WORLD WEEKS DATASETS PERMUTATIONS SEED

No market data and none of the project's strategy code. Everything below was fixed before any result of this
study was seen and is not tuned afterwards.

Registry mirrored (60 trials = 20 per instrument x 3 independent synthetic instruments):
  signal timeframe  trials/instrument  synthetic stand-in (NOT the real strategy)
  M15   7   3 x range breakout (lookback 12/24/48 bars, hold 8)  +  4 x narrow-range follow (n = 2/4/7/20, hold 4)
  H1   11   the same 7 on H1 bars  +  4 x "three same-colour bars" continuation (hold 1/2/4/8)
  H4    1   Donchian 20/10 on closes, both sides
  D1    1   Donchian 20/10 on closes, both sides
  -> M15 21, H1 33, H4 3, D1 3, exactly as in the registry.

One permutation index k: every trial is re-evaluated on a permuted series whose block length depends on the
trial's signal timeframe, and ONE statistic is taken: T(k) = max over all 60 trials of the annualised Sharpe.
p = (1 + #{T(k) >= T_obs}) / (n + 1). Group p-values are never combined afterwards.
Blocks are exchanged only among blocks at the same position in the week.

Block candidates per signal timeframe (81 configurations, all evaluated from the same permutations):
  M15: M1, M5, M15      H1: M5, M15, H1      H4: M15, H1, H4      D1: H1, H4, D1

Worlds (M1 base, 24x5 week, hour-of-week volatility profile):
  null_iid        independent returns
  null_garch      GARCH(1,1) at M1 (0.05, 0.945), no predictability
  short_alpha     null_garch + hidden drift regimes, mean 4 hours, 0.10 sigma_H1 per hour
  trend_alpha     null_garch + hidden drift regimes, mean 10 days, 0.04 sigma_H1 per hour
  donchian_alpha  null_garch + drift 0.06 sigma_H1 per hour in the direction of an open Donchian 20/10 daily position
"""

from __future__ import annotations

import hashlib
import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

WEEK1 = 7200  # M1 bars in a 24x5 week
TFS = ("M15", "H1", "H4", "D1")
CANDS = {"M15": ("M1", "M5", "M15"), "H1": ("M5", "M15", "H1"), "H4": ("M15", "H1", "H4"), "D1": ("H1", "H4", "D1")}
BARS_PER_YEAR = {"M15": 4 * 120 * 52, "H1": 120 * 52, "H4": 30 * 52, "D1": 5 * 52}
# block name -> (base resolution in minutes, block length in base bars, signal timeframes evaluated on it)
BLOCKS = {"M1": (1, 1, ("M15",)), "M5": (5, 1, ("M15", "H1")), "M15": (5, 3, ("M15", "H1", "H4")),
          "H1": (5, 12, ("H1", "H4", "D1")), "H4": (5, 48, ("H4", "D1")), "D1": (5, 288, ("D1",))}
TF_MIN = {"M15": 15, "H1": 60, "H4": 240, "D1": 1440}
DRIFT = {"short_alpha": (240, 0.10), "trend_alpha": (14400, 0.04)}


def garch(n: int, rng: np.random.Generator) -> np.ndarray:
    z = rng.standard_normal(n).tolist()
    a, b = 0.05, 0.945
    w = 1 - a - b
    out = [0.0] * n
    var, prev = 1.0, z[0]
    out[0] = prev
    for t in range(1, n):
        var = w + a * prev * prev + b * var
        prev = var**0.5 * z[t]
        out[t] = prev
    return np.asarray(out)


def make(world: str, weeks: int, rng: np.random.Generator) -> np.ndarray:
    n = WEEK1 * weeks
    h = (np.arange(WEEK1) // 60) % 24
    prof = np.tile(0.6 + 0.8 * np.exp(-((h - 14) ** 2) / 18.0), weeks)
    e = rng.standard_normal(n) if world == "null_iid" else garch(n, rng)
    per_m1 = np.sqrt(60.0) / 60.0  # sigma_H1 per hour expressed per M1 bar in sigma_M1 units
    if world in DRIFT:
        mean_len, size = DRIFT[world]
        sign = np.empty(n)
        s, t = rng.choice((-1.0, 1.0)), 0
        while t < n:
            length = int(rng.geometric(1.0 / mean_len))
            sign[t:t + length] = s
            s, t = -s, t + length
        e = e + size * per_m1 * sign
    elif world == "donchian_alpha":
        days = n // 1440
        base = (prof * e).reshape(days, 1440)
        add = prof.reshape(days, 1440) * 0.06 * per_m1
        closes: list[float] = []
        level, pos = 0.0, 0
        out = np.empty_like(base)
        for d in range(days):
            out[d] = base[d] + pos * add[d]
            level += float(out[d].sum())
            closes.append(level)
            if d >= 20:
                prev20, prev10 = closes[d - 20:d], closes[d - 10:d]
                if pos == 1 and level < min(prev10) or pos == -1 and level > max(prev10):
                    pos = 0
                if pos == 0:
                    pos = 1 if level > max(prev20) else -1 if level < min(prev20) else 0
        return 0.001 * out.reshape(-1)
    return 0.001 * prof * e


def tmax(c: np.ndarray, w: int) -> np.ndarray:
    """Maximum of the trailing window t-w+1..t (the first w-1 values use the shorter window)."""
    return pd.Series(c).rolling(w, min_periods=1).max().to_numpy()


def tmin(c: np.ndarray, w: int) -> np.ndarray:
    return pd.Series(c).rolling(w, min_periods=1).min().to_numpy()


def sharpe(pos: np.ndarray, x: np.ndarray, ann: float) -> float:
    pnl = pos[:-1] * x[1:]
    sd = pnl.std()
    return float(pnl.mean() / sd * ann) if sd > 0 else -np.inf


def hold(ev: np.ndarray, h: int) -> np.ndarray:
    """Position = direction of the most recent event, kept for h bars after the event bar."""
    idx = np.arange(len(ev))
    last = np.maximum.accumulate(np.where(ev != 0, idx, -1))
    return np.where((last >= 0) & (idx - last < h), ev[np.maximum(last, 0)], 0.0)


def short_tf_group(x: np.ndarray, tf: str) -> float:
    ann = np.sqrt(BARS_PER_YEAR[tf])
    c = np.cumsum(x)
    best = -np.inf
    for look in (12, 24, 48):  # range breakout of the previous `look` closes
        hi = tmax(c, look)
        lo = tmin(c, look)
        ev = np.zeros(len(x))
        ev[1:] = np.where(c[1:] > hi[:-1], 1.0, np.where(c[1:] < lo[:-1], -1.0, 0.0))
        ev[:look] = 0.0
        best = max(best, sharpe(hold(ev, 8), x, ann))
    a = np.abs(x)
    for n in (2, 4, 7, 20):  # narrowest bar of the last n -> follow the next bar's direction
        mn = tmin(a, n)
        narrow = a <= mn
        narrow[:n] = False
        ev = np.zeros(len(x))
        ev[1:] = np.where(narrow[:-1], np.sign(x[1:]), 0.0)
        best = max(best, sharpe(hold(ev, 4), x, ann))
    if tf == "H1":
        s = np.sign(x)
        ev = np.zeros(len(x))
        ev[2:] = np.where((s[2:] == s[1:-1]) & (s[1:-1] == s[:-2]), s[2:], 0.0)
        for h in (1, 2, 4, 8):
            best = max(best, sharpe(hold(ev, h), x, ann))
    return best


def donchian(x: np.ndarray, tf: str) -> float:
    c = np.cumsum(x)
    hi20 = tmax(c, 20)  # window t-19..t
    lo20 = tmin(c, 20)
    hi10 = tmax(c, 10)
    lo10 = tmin(c, 10)
    up = (c[20:] > hi20[19:-1]).tolist()
    dn = (c[20:] < lo20[19:-1]).tolist()
    xl = (c[20:] < lo10[19:-1]).tolist()
    xs = (c[20:] > hi10[19:-1]).tolist()
    pos = [0.0] * len(up)
    p = 0.0
    for i in range(len(up)):
        if p > 0 and xl[i] or p < 0 and xs[i]:
            p = 0.0
        if p == 0.0:
            p = 1.0 if up[i] else -1.0 if dn[i] else 0.0
        pos[i] = p
    return sharpe(np.asarray(pos), x[20:], np.sqrt(BARS_PER_YEAR[tf]))


def group_stat(bars: np.ndarray, tf: str) -> float:
    return short_tf_group(bars, tf) if tf in ("M15", "H1") else donchian(bars, tf)


def agg(a: np.ndarray, k: int) -> np.ndarray:
    return a.reshape(-1, k).sum(axis=1)


def permute(a: np.ndarray, weeks: int, block: int, rng: np.random.Generator) -> np.ndarray:
    m = a.reshape(weeks, -1, block)
    idx = rng.random((weeks, m.shape[1])).argsort(axis=0)
    return np.take_along_axis(m, idx[:, :, None], axis=0).reshape(-1)


def main() -> None:
    out, world, weeks, datasets, perms, seed = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])
    rng = np.random.default_rng([seed, weeks, perms, sum(map(ord, world))])
    configs = list(itertools.product(*(CANDS[tf] for tf in TFS)))
    keys = [(tf, b) for tf in TFS for b in CANDS[tf]]
    t0 = time.perf_counter()
    p_cfg = np.empty((datasets, len(configs)))
    p_alone = np.empty((datasets, len(keys)))
    obs_rows = []
    perm_seconds = 0.0
    for ds in range(datasets):
        series = [make(world, weeks, rng) for _ in range(3)]  # three independent instruments
        base = [{1: r, 5: agg(r, 5)} for r in series]
        obs = {tf: max(group_stat(agg(b[1], TF_MIN[tf]), tf) for b in base) for tf in TFS}
        null = {k: np.full(perms, -np.inf) for k in keys}
        t1 = time.perf_counter()
        for k in range(perms):
            for b in base:
                for name, (res, blk, tfs) in BLOCKS.items():
                    q = permute(b[res], weeks, blk, rng)
                    for tf in tfs:
                        v = group_stat(agg(q, TF_MIN[tf] // res), tf)
                        if v > null[(tf, name)][k]:
                            null[(tf, name)][k] = v
        perm_seconds += time.perf_counter() - t1
        t_obs = max(obs.values())
        for ci, cfg in enumerate(configs):
            t_null = np.maximum.reduce([null[(tf, b)] for tf, b in zip(TFS, cfg)])
            p_cfg[ds, ci] = (1 + (t_null >= t_obs).sum()) / (perms + 1)
        for ki, key in enumerate(keys):
            p_alone[ds, ki] = (1 + (null[key] >= obs[key[0]]).sum()) / (perms + 1)
        obs_rows.append([obs[tf] for tf in TFS])
    o = np.array(obs_rows)
    res: dict = {"world": world, "weeks": weeks, "datasets": datasets, "permutations": perms, "seed": seed, "trials": {"M15": 21, "H1": 33, "H4": 3, "D1": 3},
                 "observed_group_best_sharpe_median": {tf: round(float(np.median(o[:, i])), 3) for i, tf in enumerate(TFS)},
                 "share_of_datasets_where_group_holds_the_overall_max": {tf: round(float((o.argmax(axis=1) == i).mean()), 3) for i, tf in enumerate(TFS)},
                 "seconds_per_permutation_all_candidates_3_instruments": round(perm_seconds / (datasets * perms), 3),
                 "configs": [{"blocks": dict(zip(TFS, cfg)), "reject_0.05": round(float((p_cfg[:, ci] <= 0.05).mean()), 4), "reject_0.10": round(float((p_cfg[:, ci] <= 0.10).mean()), 4)}
                             for ci, cfg in enumerate(configs)],
                 "group_alone": [{"tf": tf, "block": b, "reject_0.05": round(float((p_alone[:, ki] <= 0.05).mean()), 4)} for ki, (tf, b) in enumerate(keys)],
                 "p_values_sha256": hashlib.sha256(np.round(p_cfg, 6).tobytes()).hexdigest(), "elapsed_seconds": round(time.perf_counter() - t0, 1)}
    res["result_sha256"] = hashlib.sha256(json.dumps(res, sort_keys=True).encode()).hexdigest()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    np.save(out.with_suffix(".p.npy"), p_cfg)
    print(world, weeks, "done", res["elapsed_seconds"], "s; per permutation", res["seconds_per_permutation_all_candidates_3_instruments"])


if __name__ == "__main__":
    main()
