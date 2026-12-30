"""Tick-data quality report for Exness-style monthly ZIPs (D-019 pilot).

Reads CSV *as text* straight from the ZIP (never extracts to disk, never executes anything).
Guards: refuses members whose declared uncompressed size is implausible (zip-bomb check).
Usage: python tick_quality.py <zip_dir> <out_json>
"""
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

MAX_UNCOMPRESSED = 3 * 1024**3  # 3 GiB per member
EXPECTED_COLS = ["Exness", "Symbol", "Timestamp", "Bid", "Ask"]


def analyse(path: Path) -> dict:
    out: dict = {"file": path.name}
    with zipfile.ZipFile(path) as zf:
        bad = zf.testzip()
        members = [(i.filename, i.file_size, i.compress_size) for i in zf.infolist()]
        out["members"] = members
        out["testzip"] = bad or "ok"
        if len(members) != 1 or not members[0][0].lower().endswith(".csv"):
            out["problem"] = "unexpected ZIP layout"
            return out
        if members[0][1] > MAX_UNCOMPRESSED:
            out["problem"] = f"declared size {members[0][1]} too large"
            return out
        with zf.open(members[0][0]) as fh:
            df = pd.read_csv(fh, dtype={"Bid": "float64", "Ask": "float64"})
    out["columns"] = list(df.columns)
    if list(df.columns) != EXPECTED_COLS:
        out["problem"] = "unexpected columns"
        return out
    ts_raw = df["Timestamp"]
    out["timestamp_sample"] = [str(ts_raw.iloc[0]), str(ts_raw.iloc[-1])]
    out["timestamp_has_tz_marker"] = bool(ts_raw.astype(str).str.endswith("Z").all())
    ts = pd.to_datetime(ts_raw.str.replace("Z", "", regex=False), format="mixed", utc=True)
    out["ticks"] = int(len(df))
    out["symbols"] = sorted(df["Symbol"].unique().tolist())
    out["first_ts"], out["last_ts"] = str(ts.iloc[0]), str(ts.iloc[-1])
    bid, ask = df["Bid"].to_numpy(), df["Ask"].to_numpy()
    out["bid_gt_ask"] = int((bid > ask).sum())
    out["nan_rows"] = int(df[["Bid", "Ask"]].isna().any(axis=1).sum())
    out["nonpositive_price_rows"] = int(((bid <= 0) | (ask <= 0)).sum())
    t = ((ts - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta(milliseconds=1)).to_numpy()  # unit-safe epoch ms
    out["non_monotonic_ts"] = int((np.diff(t) < 0).sum())
    out["exact_duplicate_rows"] = int(df.duplicated(["Timestamp", "Bid", "Ask"]).sum())
    spread = ask - bid
    q = np.nanpercentile(spread, [50, 95, 99, 99.9])
    out["spread"] = {"min": float(np.nanmin(spread)), "median": float(q[0]), "p95": float(q[1]),
                     "p99": float(q[2]), "p99.9": float(q[3]), "max": float(np.nanmax(spread)),
                     "zero_spread_share": float((spread == 0).mean())}
    # price precision: max decimals seen in the raw text of the first 200k rows
    sample = df["Bid"].head(200_000).map(lambda v: len(repr(v).split(".")[-1]) if "." in repr(v) else 0)
    out["max_decimals_bid"] = int(sample.max())
    # gaps: weekdays only, > 5 minutes between consecutive ticks
    # pandas 3 parses to datetime64[us]; `t` (epoch ms) is computed above with a unit-safe expression
    gaps = np.diff(t)
    wd = ts.dt.day_of_week.to_numpy()[:-1]  # Mon=0
    big = np.where(gaps > 5 * 60_000)[0]
    weekday_gaps = [(str(ts.iloc[i]), float(gaps[i] / 60_000)) for i in big if wd[i] < 4]
    out["gaps_gt5min_total"] = int(len(big))
    out["gaps_gt5min_weekday_mon_thu"] = weekday_gaps[:10]
    out["gaps_gt5min_weekday_mon_thu_count"] = len(weekday_gaps)
    out["longest_gap_min"] = float(gaps.max() / 60_000) if len(gaps) else 0.0
    # weekend ticks: Saturday any time, Sunday before 21:00 UTC, Friday after 22:00 UTC
    dow, hr = ts.dt.day_of_week.to_numpy(), ts.dt.hour.to_numpy()
    weekend = (dow == 5) | ((dow == 6) & (hr < 21)) | ((dow == 4) & (hr >= 22))
    out["ticks_in_weekend_window"] = int(weekend.sum())
    # price jumps between consecutive mids
    mid = (bid + ask) / 2
    rel = np.abs(np.diff(mid)) / mid[:-1]
    out["max_rel_jump"] = float(rel.max()) if len(rel) else 0.0
    out["jumps_gt_0.2pct"] = int((rel > 0.002).sum())
    out["mid_min_max"] = [float(mid.min()), float(mid.max())]
    out["ticks_per_day_median"] = float(pd.Series(1, index=ts).resample("1D").sum().replace(0, np.nan).median())
    return out


def main() -> None:
    d, o = Path(sys.argv[1]), Path(sys.argv[2])
    res = [analyse(p) for p in sorted(d.glob("*.zip"))]
    o.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    for r in res:
        if "problem" in r:
            print(r["file"], "PROBLEM:", r["problem"]); continue
        s = r["spread"]
        print(f"{r['file'][7:-4]:16s} ticks={r['ticks']:>9,d} b>a={r['bid_gt_ask']} dup={r['exact_duplicate_rows']} nonmono={r['non_monotonic_ts']} "
              f"spr med/p99={s['median']:.5f}/{s['p99']:.5f} zero%={s['zero_spread_share']*100:.1f} dec={r['max_decimals_bid']} "
              f"wkd_gaps={r['gaps_gt5min_weekday_mon_thu_count']} wkend_ticks={r['ticks_in_weekend_window']} jumps>0.2%={r['jumps_gt_0.2pct']} tzZ={r['timestamp_has_tz_marker']}")


if __name__ == "__main__":
    main()
