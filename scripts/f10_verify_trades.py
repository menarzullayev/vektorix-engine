"""Independent check of the finished run: side, entry and exit of every trade of one journal, without any project code.

    python scripts/f10_verify_trades.py JOURNAL.jsonl DATA_DIR     (DATA_DIR/macro/fred/DFII10.csv, DATA_DIR/curated/exness/XAUUSD)

Yields come from FRED (the run used the Treasury files), prices from the raw ticks with the spread widened x1.6 and x1.5. The gap stress
(G90) is not repeated: trades that enter or leave on the first tick after a closure differ in price and are printed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

NY = "America/New_York"


def main(journal: str, data: str) -> None:
    trades = [json.loads(s) for s in Path(journal).read_text(encoding="utf-8").splitlines()]
    y = pd.read_csv(f"{data}/macro/fred/DFII10.csv", index_col=0, parse_dates=True, na_values=".")["DFII10"].dropna()
    week = y.resample("W-SUN").last().diff().round(4)
    cache: dict[str, tuple[np.ndarray, ...]] = {}

    def month(m: str) -> tuple[np.ndarray, ...]:
        if m not in cache:
            t = pq.read_table(f"{data}/curated/exness/XAUUSD/{m}.parquet", columns=["ts", "bid_i", "ask_i"]).to_pandas()
            ts = pd.to_datetime(t.ts, utc=True).astype("datetime64[ms, UTC]").astype("int64").to_numpy()
            cache[m] = (ts, t.bid_i.to_numpy("int64"), t.ask_i.to_numpy("int64"))
            while len(cache) > 2:
                cache.pop(next(iter(cache)))
        return cache[m]

    count = {"side": 0, "entry_time": 0, "entry_price": 0, "exit_time": 0, "exit_price": 0}
    for t in trades:
        e = pd.Timestamp(t["entry_ms"], unit="ms", tz="UTC").tz_convert(NY)
        monday = pd.Timestamp(e.date()) - pd.Timedelta(days=e.weekday())
        due, friday = (int((monday + pd.Timedelta(hours=h)).tz_localize(NY).timestamp() * 1000) for h in (3, 112))
        s = t["side"]
        months = sorted({pd.Timestamp(x, unit="ms").strftime("%Y-%m") for x in (due, t["exit_ms"])})
        ts, bid, ask = (np.concatenate(c) for c in zip(*map(month, months), strict=True))
        mid, spread = (bid + ask) / 2, np.floor(1.5 * np.floor(1.6 * (ask - bid) + 0.5) + 0.5)
        i, k = np.searchsorted(ts, due), np.searchsorted(ts, friday)
        quote = mid - s * spread / 2  # the side on which the position is closed
        hit = np.flatnonzero(s * (quote[i + 1 : k + 1] - t["stop_px"]) <= 0)
        j = i + 1 + hit[0] if len(hit) else k
        wrong = {
            "side": s != -np.sign(week[monday - pd.Timedelta(days=1)]),
            "entry_time": ts[i] != t["entry_ms"],
            "entry_price": abs(mid[i] + s * spread[i] / 2 - t["entry_px"]) > 1.01,
            "exit_time": ts[j] != t["exit_ms"],
            "exit_price": abs(quote[j] - t["exit_px"]) > 1.01,
        }
        for n, w in wrong.items():
            count[n] += bool(w)
        if any(wrong.values()):
            exit_at = pd.Timestamp(t["exit_ms"], unit="ms", tz="UTC").tz_convert(NY)
            print(e.strftime("%F %T"), "->", exit_at.strftime("%F %T"), t["exit_reason"], [n for n, w in wrong.items() if w])
    print(len(trades), "trades; differences:", count)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
