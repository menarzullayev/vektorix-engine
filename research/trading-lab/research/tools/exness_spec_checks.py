"""Read-only checks of the curated Exness ticks against Exness' published trading conditions.

For a few recent months: weekend close/open times, the gold daily break and the spread distribution.
Nothing is written to the dataset.

Usage: python -I exness_spec_checks.py CURATED_ROOT OUT.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

MONTHS = {"summer": "2026-07", "winter": "2026-01"}
SYMBOLS = ("EURUSD", "GBPUSD", "XAUUSD")


def load(root: Path, symbol: str, month: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    pf = pq.ParquetFile(root / symbol / f"{month}.parquet")
    digits = int(pf.schema_arrow.metadata[b"vektorix.price_decimals"])
    t = pf.read(columns=["ts", "bid_i", "ask_i"])
    ts = t.column("ts").to_numpy().astype("datetime64[ms]").astype(np.int64)
    return ts, t.column("bid_i").to_numpy().astype(np.int64), t.column("ask_i").to_numpy().astype(np.int64), digits


def hhmmss(ms: int) -> str:
    return pd.Timestamp(int(ms), unit="ms").strftime("%a %H:%M:%S")


def main() -> None:
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    result: dict = {}
    for season, month in MONTHS.items():
        for symbol in SYMBOLS:
            ts, bid, ask, digits = load(root, symbol, month)
            gaps = np.diff(ts)
            big = np.flatnonzero(gaps > 30 * 60_000)
            weekend = [(hhmmss(ts[i]), hhmmss(ts[i + 1]), round(gaps[i] / 3_600_000, 2)) for i in big if gaps[i] > 24 * 3_600_000]
            daily = [(hhmmss(ts[i]), hhmmss(ts[i + 1]), round(gaps[i] / 60_000, 1)) for i in big if gaps[i] <= 24 * 3_600_000]
            spread = ask - bid
            pip = 10 if digits in (5, 3) else 1  # points per pip: 5-digit FX -> 10; gold (3 digits) pip 0.01 -> 10 points
            result[f"{symbol}:{season}:{month}"] = {
                "digits": digits,
                "ticks": int(len(ts)),
                "weekend_gaps_last_tick_first_tick_hours": weekend,
                "other_gaps_over_30min": daily[:12],
                "other_gaps_count": len(daily),
                "spread_points": {"min": int(spread.min()), "p1": float(np.percentile(spread, 1)), "p10": float(np.percentile(spread, 10)),
                                  "median": float(np.median(spread)), "mean": round(float(spread.mean()), 2), "p90": float(np.percentile(spread, 90))},
                "spread_pips": {"min": int(spread.min()) / pip, "median": float(np.median(spread)) / pip, "mean": round(float(spread.mean()) / pip, 3)},
                "share_spread_below_0.2_pip": round(float((spread < 0.2 * pip).mean()), 4),
            }
            r = result[f"{symbol}:{season}:{month}"]
            print(symbol, season, month, "weekends", weekend[:2], "| daily", daily[:2], "| spread pips", r["spread_pips"], "| <0.2 pip", r["share_spread_below_0.2_pip"])
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
