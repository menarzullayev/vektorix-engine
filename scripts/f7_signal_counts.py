"""F7 stage 1: number of entry signals per pair, 2016-10 .. 2026-10. Counts only, no returns and no P/L.

Usage: python scripts/f7_signal_counts.py --data <curated/exness> --cache <dir> --out <report.json>
"""

from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np

from vektorix.backtest import f7_signals as f7
from vektorix.backtest.f6_data import DAY_MS, FIRST_MONTH, LAST_MONTH, digits_of, h4_bars_months
from vektorix.backtest.mt5_ticks import ny_close_server_ms_np

H1_MS = 3_600_000
S1_FROM_MS = 1_491_004_800_000  # 2017-04-01, start of the S1 window (it ends with 2021)
CONTRACT = {"EURUSD": 100_000, "GBPUSD": 100_000, "XAUUSD": 100}
SPREAD_POINTS = {"EURUSD": 7, "GBPUSD": 9}  # median spreads of S1; 0.01 lot = 0.01 USD per point
GATES = ("B1", "B2a", "B2b", "B3")


def load(symbol: str, first: str, last: str, data: str, cache: str) -> str:
    out = Path(cache) / f"{symbol}-{first}-{last}-h1.npz"
    if not out.exists():
        rep: dict[str, int] = {}
        b = h4_bars_months(Path(data), symbol, first, last, H1_MS, rep)
        scale = 10.0 ** -digits_of(Path(data), symbol, first)
        np.savez(out, open_ms=b["open_ms"], close=b["close"] * scale, cleaning=json.dumps(rep))
    return str(out)


def pair_report(
    a: str, b: str, bars: dict[str, tuple[np.ndarray, np.ndarray]]
) -> dict[str, object]:
    t, ia, ib = np.intersect1d(bars[a][0], bars[b][0], assume_unique=True, return_indices=True)
    ca, cb = bars[a][1][ia], bars[b][1][ib]
    srv_day = ny_close_server_ms_np(t) // DAY_MS
    last = np.flatnonzero(np.r_[np.diff(srv_day) != 0, True])
    month = srv_day[last].astype("datetime64[D]").astype("datetime64[M]").astype(np.int64)
    year = t.astype("datetime64[ms]").astype("datetime64[Y]").astype(int) + 1970
    rep: dict[str, object] = {
        "h1_bars": len(t),
        "days": len(last),
        "days_per_week_check": round(len(last) / ((t[-1] - t[0]) / (7 * DAY_MS)), 2),
    }
    m0 = int(month[0]) + 12
    for renorm in (False, True):
        runs = [f7.ggr_entries(ca[last], cb[last], month, m0 + k, renorm) for k in range(6)]
        rep[f"source_{'renormalised' if renorm else 'continued'}"] = {
            "entries": len(runs[0]),
            "six_staggered_starts": [len(r) for r in runs],
            "sigma_median": round(float(np.median([e.sigma for e in runs[0]])), 4)
            if runs[0]
            else None,
        }
    la, lb = np.log(ca), np.log(cb)
    for win in (120, 480):
        alpha, beta, sigma = f7.rolling_fit(la, lb, win)
        z = (la - alpha - beta * lb) / sigma
        z_s1 = f7.s1_z(la, lb, win)
        in_s1 = (year >= 2017) & (year <= 2021) & (t >= S1_FROM_MS)
        rep[f"beta_W{win}_p05_p50_p95"] = [
            round(float(q), 2) for q in np.nanquantile(beta, [0.05, 0.5, 0.95])
        ]
        for z0 in (2.0, 2.5):
            res: dict[str, object] = {
                "s1_formula_in_s1_window": int(in_s1[f7.crossings(z_s1, z0)].sum()),
                "raw_crossings": len(f7.crossings(z, z0)),
            }
            for name, g in {"no_gates": (), **{k: (k,) for k in GATES}, "all_gates": GATES}.items():
                es = f7.z_entries(la, lb, win, z0, g)
                r: dict[str, object] = {"entries": len(es)}
                if name in ("no_gates", "all_gates"):
                    lots = [
                        f7.smallest_loss_at_stop(
                            e, 0.01 * CONTRACT[a] * ca[e.i], 0.01 * CONTRACT[b] * cb[e.i]
                        )
                        for e in es
                    ]
                    ok = np.array([v[0] for v in lots if v is not None])
                    r["lot_pair_exists"] = len(ok)
                    r["min_loss_at_stop_usd_p5_p50"] = (
                        [round(float(q), 2) for q in np.quantile(ok, [0.05, 0.5])]
                        if len(ok)
                        else None
                    )
                    r["fits_3pct_of_50"] = int((ok <= 1.5).sum())
                    r["fits_3pct_of_100"] = int((ok <= 3.0).sum())
                    if (a, b) == ("EURUSD", "GBPUSD") and len(ok):
                        cost = np.array(
                            [
                                2 * 0.01 * (SPREAD_POINTS[a] * v[1] + SPREAD_POINTS[b] * v[2])
                                for v in lots
                                if v is not None
                            ]
                        )
                        r["fits_and_cost_within_15pct_of_risk"] = {
                            str(c): int(((ok <= 0.03 * c) & (cost <= 0.15 * ok)).sum())
                            for c in (50, 100)
                        }
                    r["by_year"] = (
                        {
                            int(y): int(c)
                            for y, c in zip(
                                *np.unique(year[[e.i for e in es]], return_counts=True), strict=True
                            )
                        }
                        if es
                        else {}
                    )
                res[name] = r
            rep[f"register_W{win}_z{z0}"] = res
    return rep


def main() -> None:
    p = argparse.ArgumentParser()
    for k in ("--data", "--cache", "--out"):
        p.add_argument(k, required=True)
    p.add_argument("--first", default=FIRST_MONTH)
    p.add_argument("--last", default=LAST_MONTH)
    a = p.parse_args()
    t0 = time.monotonic()
    Path(a.cache).mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(2) as ex:  # 2 workers: RAM limit of the machine
        jobs = {
            s: ex.submit(load, s, a.first, a.last, a.data, a.cache)
            for s in ("XAUUSD", "EURUSD", "GBPUSD")
        }
        files = {}
        for n, (s, j) in enumerate(jobs.items(), 1):
            files[s] = j.result()
            print(f"Progress: {n}/3 bars {s}, elapsed {time.monotonic() - t0:.0f}s", flush=True)
    bars, rep = {}, {"window": [a.first, a.last], "cleaning": {}, "pairs": {}}
    for s, f in files.items():
        d = np.load(f)
        bars[s] = (d["open_ms"], d["close"])
        rep["cleaning"][s] = json.loads(str(d["cleaning"]))
    pairs = list(combinations(("EURUSD", "GBPUSD", "XAUUSD"), 2))
    for n, (x, y) in enumerate(pairs, 1):
        rep["pairs"][f"{x}/{y}"] = pair_report(x, y, bars)
        print(f"Progress: {n}/{len(pairs)} pairs, elapsed {time.monotonic() - t0:.0f}s", flush=True)
    Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
