"""Sensitivity of bid bars to the measured clock drift in CLOCK_DRIFT instrument-months.

For every flagged instrument-month the Exness ticks are bucketed into bars twice: with the timestamps as stored,
and with each tick shifted by the weekly lag measured against HistData (positive lag = Exness late, so the tick is
moved `lag` seconds earlier). The two bar sets are compared. Nothing is written back to the dataset: this is a
what-if measurement, and which clock is actually off remains an inference.

Bars: bid price. M15/H1 on the UTC grid; H4/D1 anchored at 17:00 America/New_York.

Usage: python -I clock_drift_bar_impact.py EXNESS_ROOT DRIFT.json FLAGGED.json OUT.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import cross_source_compare as c  # noqa: E402

WEEK_MS = 7 * 86_400_000
FRAMES = {"M15": 900_000, "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}


def bar_ids(ts_ms: np.ndarray, frame: str) -> np.ndarray:
    size = FRAMES[frame]
    if frame in ("M15", "H1"):
        return ts_ms // size
    wall = pd.to_datetime(ts_ms, unit="ms", utc=True).tz_convert("America/New_York").tz_localize(None)
    local_ms = wall.astype("datetime64[ms]").astype("int64") + 7 * 3_600_000  # 17:00 NY -> 00:00
    return np.asarray(local_ms) // size


def ohlc(ids: np.ndarray, price: np.ndarray) -> pd.DataFrame:
    return pd.Series(price).groupby(ids).agg(["first", "max", "min", "last"])


def measure(symbol: str, month: str, weeks: list[dict], exness_root: Path) -> dict:
    ts, bid, _ask, dec = c.load_exness(exness_root / symbol / f"{month}.parquet")
    ts = np.asarray(ts, dtype="int64")
    bid = np.asarray(bid, dtype="float64")
    pip = 0.0001 if dec == 5 else 0.1
    start_ms = (int(ts[0]) // 1000) * 1000
    lag_by_week = {r["week_start_utc"]: r["best_lag_s"] for r in weeks}
    week_idx = (ts - start_ms) // WEEK_MS
    lag = np.zeros(len(ts), dtype="int64")
    for k in np.unique(week_idx):
        label = pd.Timestamp(start_ms + int(k) * WEEK_MS, unit="ms").strftime("%Y-%m-%d")
        lag[week_idx == k] = lag_by_week.get(label, 0)
    shifted = ts - lag * 1000
    order = np.argsort(shifted, kind="stable")  # a lag change between weeks can reorder a few ticks
    shifted_sorted, bid_sorted = shifted[order], bid[order]
    out: dict = {"symbol": symbol, "month": month, "ticks": int(len(ts)), "ticks_shifted": int((lag != 0).sum()),
                 "lags_s": [r["best_lag_s"] for r in weeks], "frames": {}}
    for frame in FRAMES:
        a_ids, b_ids = bar_ids(ts, frame), bar_ids(shifted, frame)
        moved = int((a_ids != b_ids).sum())
        a, b = ohlc(a_ids, bid), ohlc(bar_ids(shifted_sorted, frame), bid_sorted)
        both = a.add_suffix("_a").join(b.add_suffix("_b"), how="inner")
        d = {col: np.abs(both[f"{col}_a"].to_numpy() - both[f"{col}_b"].to_numpy()) / pip for col in ("first", "max", "min", "last")}
        any_diff = (d["first"] > 1e-9) | (d["max"] > 1e-9) | (d["min"] > 1e-9) | (d["last"] > 1e-9)
        hl = np.maximum(d["max"], d["min"])
        n = len(a)
        out["frames"][frame] = {
            "bars": int(n),
            "bars_only_in_one_set": int(len(a) + len(b) - 2 * len(both)),
            "ticks_moved_to_other_bar": moved,
            "ticks_moved_ppm": round(moved / len(ts) * 1e6, 1),
            "bars_any_ohlc_changed": int(any_diff.sum()),
            "bars_changed_pct": round(float(any_diff.sum()) / n * 100, 2),
            "close_changed_ge_1pip": int((d["last"] >= 1).sum()),
            "open_changed_ge_1pip": int((d["first"] >= 1).sum()),
            "high_or_low_changed": int((hl > 1e-9).sum()),
            "high_or_low_changed_ge_1pip": int((hl >= 1).sum()),
            "max_close_diff_pips": round(float(d["last"].max()), 2),
            "max_high_low_diff_pips": round(float(hl.max()), 2),
            "p99_close_diff_pips": round(float(np.percentile(d["last"], 99)), 3),
        }
    return out


def main() -> None:
    exness_root, drift_path, flagged_path, out_path = (Path(a) for a in sys.argv[1:5])
    drift = json.loads(drift_path.read_text(encoding="utf-8"))
    flagged = json.loads(flagged_path.read_text(encoding="utf-8"))["flagged"]
    results = []
    for row in flagged:
        key = f"{row['symbol']}:{row['month']}"
        res = measure(row["symbol"], row["month"], drift[key], exness_root)
        results.append(res)
        f = res["frames"]
        print(key, {k: (v["bars_any_ohlc_changed"], v["bars"], v["max_close_diff_pips"]) for k, v in f.items()}, flush=True)
        out_path.write_text(json.dumps(results, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
