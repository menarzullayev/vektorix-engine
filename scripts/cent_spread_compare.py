"""Spread of the Exness Standard Cent symbols (``XAUUSDc`` ..) against the Pro ticks of our data set, sampled months. Costs only.

Usage: python scripts/cent_spread_compare.py --cent <folder of Exness_*c_YYYY_MM.zip> --pro <curated/exness> --out <report.json>
"""

from __future__ import annotations

import argparse
import json
import re
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as pc

from vektorix.backtest.f6_data import clean_ticks, digits_of, load_ticks

MIN = 60_000
NAME = re.compile(r"Exness_([A-Z]{6})c_(\d{4})_(\d{2})\.zip")


def read_cent(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    with zipfile.ZipFile(path) as z, z.open(z.namelist()[0]) as f:
        t = pc.read_csv(f, convert_options=pc.ConvertOptions(include_columns=["Timestamp", "Bid", "Ask"],
                        column_types={"Timestamp": pa.timestamp("ms", tz="UTC"), "Bid": pa.float64(), "Ask": pa.float64()}))
    ts = t.column("Timestamp").cast(pa.int64()).to_numpy()
    keep, _ = clean_ticks(ts)
    return ts[keep], t.column("Bid").to_numpy()[keep], t.column("Ask").to_numpy()[keep]


def minutes(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray) -> pd.DataFrame:
    """Last quote of each minute."""
    last = np.flatnonzero(np.r_[np.diff(ts // MIN) != 0, True])
    return pd.DataFrame({"bid": bid[last], "ask": ask[last]}, index=ts[last] // MIN)


def one(path: str, pro: str) -> tuple[str, dict[str, object]]:
    m = NAME.fullmatch(Path(path).name)
    if m is None:
        raise ValueError(path)
    sym, month = m[1], f"{m[2]}-{m[3]}"
    c_ts, c_bid, c_ask = read_cent(Path(path))
    p_ts, p_bid, p_ask, _ = load_ticks(Path(pro), sym, month, month)
    s = 10.0 ** -digits_of(Path(pro), sym, month)
    j = minutes(c_ts, c_bid, c_ask).join(minutes(p_ts, p_bid * s, p_ask * s), lsuffix="_c", rsuffix="_p", how="inner")
    sc, sp = j.ask_c - j.bid_c, j.ask_p - j.bid_p
    gap = np.diff(j.index.to_numpy(), prepend=j.index[0] - 10_000)
    opening = np.zeros(len(j), dtype=bool)  # first hour after a break of 30 minutes or more
    for i in np.flatnonzero(gap >= 30):
        opening |= (j.index >= j.index[i]) & (j.index < j.index[i] + 60)
    q = lambda x: [round(float(v), 6) for v in np.quantile(x, [0.5, 0.9, 0.99])]  # noqa: E731
    mid = ((j.ask_c + j.bid_c) - (j.ask_p + j.bid_p)).abs() / 2
    return f"{sym} {month}", {
        "ticks_cent": len(c_ts), "ticks_pro": len(p_ts), "minutes_common": len(j),
        "spread_cent_p50_p90_p99": q(sc), "spread_pro_p50_p90_p99": q(sp),
        "ratio_of_means": round(float(sc.mean() / sp.mean()), 3), "ratio_p50_p90_p99": q((sc / sp)[sp > 0]),
        "ratio_of_means_opening_hour": round(float(sc[opening].mean() / sp[opening].mean()), 3),
        "cent_narrower_share": round(float((sc < sp - 1e-9).mean()), 4), "mid_gap_p50_p90_p99": q(mid),
    }


def main() -> None:
    p = argparse.ArgumentParser()
    for k in ("--cent", "--pro", "--out"):
        p.add_argument(k, required=True)
    a = p.parse_args()
    t0, files, rep = time.monotonic(), sorted(Path(a.cent).glob("Exness_*.zip")), {}
    with ProcessPoolExecutor(2) as ex:  # 2 workers: RAM limit of the machine
        for n, (k, v) in enumerate(ex.map(one, map(str, files), [a.pro] * len(files)), 1):
            rep[k] = v
            print(f"Progress: {n}/{len(files)} {k} ratio {v['ratio_of_means']} {v['spread_cent_p50_p90_p99']} pro {v['spread_pro_p50_p90_p99']} open {v['ratio_of_means_opening_hour']} narrower {v['cent_narrower_share']} mid {v['mid_gap_p50_p90_p99']}, elapsed {time.monotonic() - t0:.0f}s", flush=True)
    Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
