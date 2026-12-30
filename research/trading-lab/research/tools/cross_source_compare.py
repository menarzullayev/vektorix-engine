"""Compare one instrument-month of the Exness curated Parquet with a HistData tick ZIP.

Nothing is assumed about the HistData clock: the UTC offset is *measured* by scanning whole-hour
offsets and keeping the one with the smallest median mid-price difference on a 1-minute grid.

Usage: python -I cross_source_compare.py EXNESS.parquet HISTDATA.zip --gaps gaps_catalog.json --out result.json
"""

from __future__ import annotations

import argparse
import io
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

MIN_MS = 60_000
BACKWARD: dict[str, int] = {}


def load_exness(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    pf = pq.ParquetFile(path)
    decimals = int(pf.schema_arrow.metadata[b"vektorix.price_decimals"])
    table = pf.read(columns=["ts", "bid_i", "ask_i"])
    ts = table.column("ts").to_numpy().astype("datetime64[ms]").astype(np.int64)
    scale = 10.0**decimals
    return ts, table.column("bid_i").to_numpy() / scale, table.column("ask_i").to_numpy() / scale, decimals


def load_histdata(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (naive local ms, bid, ask); the clock offset is applied by the caller."""
    with zipfile.ZipFile(path) as zf:
        name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        raw = zf.read(name)
    frame = pd.read_csv(io.BytesIO(raw), header=None, names=["t", "bid", "ask", "v"], dtype={"t": str, "bid": float, "ask": float})
    stamp = pd.to_datetime(frame["t"], format="%Y%m%d %H%M%S%f")
    ts = stamp.to_numpy().astype("datetime64[ms]").astype(np.int64)
    BACKWARD["histdata"] = int((np.diff(ts) < 0).sum())
    order = np.argsort(ts, kind="stable")  # comparison only; the source file is not modified
    return ts[order], frame["bid"].to_numpy()[order], frame["ask"].to_numpy()[order]


DAY_MS = 86_400_000
HOUR_MS = 3_600_000


def measure_daily_offset(h_local: np.ndarray, h_mid: np.ndarray, e_min: pd.Series, pip: float) -> tuple[np.ndarray, dict[str, dict]]:
    """Measure, per HistData local day, the hours to add to reach Exness UTC (candidates 3..6).

    A day is "measured" when at least 120 joint minutes exist and the best candidate is at least 3x better
    than the runner-up; other days inherit the nearest measured day (reported as "inherited").
    """
    days = np.unique(h_local // DAY_MS)
    table = pd.DataFrame(index=days, columns=[3, 4, 5, 6], dtype=float)
    counts = pd.Series(0, index=days)
    for hours in table.columns:
        h_min = minute_last(h_local + hours * HOUR_MS, h_mid)
        joined = pd.concat([e_min, h_min], axis=1, join="inner")
        local_day = (joined.index.to_numpy() * MIN_MS - hours * HOUR_MS) // DAY_MS
        diff = pd.Series(np.abs(joined.iloc[:, 0].to_numpy() - joined.iloc[:, 1].to_numpy()) / pip)
        grouped = diff.groupby(local_day)
        table[hours] = grouped.median().reindex(days)
        counts = np.maximum(counts, grouped.size().reindex(days).fillna(0))
    report: dict[str, dict] = {}
    chosen = pd.Series(np.nan, index=days)
    for day in days:
        row = table.loc[day].dropna().sort_values()
        label = pd.Timestamp(int(day), unit="D").strftime("%Y-%m-%d")
        if counts.loc[day] >= 120 and len(row) >= 2 and row.iloc[0] * 3 <= max(row.iloc[1], 1e-9):
            chosen.loc[day] = row.index[0]
            report[label] = {"offset": int(row.index[0]), "median_abs_diff": round(float(row.iloc[0]), 3), "runner_up": round(float(row.iloc[1]), 3), "status": "measured"}
        else:
            report[label] = {"offset": None, "status": "inherited", "joint_minutes": int(counts.loc[day])}
    filled = chosen.ffill().bfill()
    if filled.isna().any():
        raise ValueError("no day in this month allows a clock-offset measurement")
    for day in days:
        label = pd.Timestamp(int(day), unit="D").strftime("%Y-%m-%d")
        if report[label]["offset"] is None:
            report[label]["offset"] = int(filled.loc[day])
    per_tick = filled.reindex(h_local // DAY_MS).to_numpy().astype(np.int64) * HOUR_MS
    return per_tick, report


def eu_summer_offset_ms(local_ms: np.ndarray) -> np.ndarray:
    """Measured HistData clock: UTC-5 in EU winter time, UTC-4 in EU summer time (last Sun of Mar .. last Sun of Oct).

    The switch falls on a weekend (market closed), so the exact switch hour does not matter.
    """
    stamp = pd.to_datetime(local_ms, unit="ms")
    out = np.full(len(local_ms), 5 * 3_600_000, dtype=np.int64)
    for year in np.unique(stamp.year):
        mar = pd.Timestamp(year=int(year), month=3, day=31)
        octo = pd.Timestamp(year=int(year), month=10, day=31)
        start = mar - pd.Timedelta(days=(mar.weekday() + 1) % 7)
        end = octo - pd.Timedelta(days=(octo.weekday() + 1) % 7)
        out[(stamp >= start) & (stamp < end)] = 4 * 3_600_000
    return out


def minute_last(ts: np.ndarray, values: np.ndarray) -> pd.Series:
    """Last value inside each UTC minute that has at least one tick (no forward fill)."""
    minute = ts // MIN_MS
    last = np.r_[minute[1:] != minute[:-1], True]
    return pd.Series(values[last], index=minute[last])


def describe(x: np.ndarray) -> dict[str, float]:
    if len(x) == 0:
        return {}
    q = np.quantile(x, [0.5, 0.95, 0.99])
    return {"median": float(q[0]), "p95": float(q[1]), "p99": float(q[2]), "max": float(np.max(x)), "mean": float(np.mean(x))}


def gaps_over(ts: np.ndarray, minutes: float) -> list[tuple[int, int]]:
    d = np.diff(ts)
    idx = np.nonzero(d > minutes * MIN_MS)[0]
    return [(int(ts[i]), int(ts[i + 1])) for i in idx]


def iso(ms: int) -> str:
    return pd.Timestamp(ms, unit="ms", tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("exness", type=Path)
    ap.add_argument("histdata", type=Path)
    ap.add_argument("--gaps", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    symbol, month = args.exness.parent.name, args.exness.stem
    e_ts, e_bid, e_ask, decimals = load_exness(args.exness)
    h_local, h_bid, h_ask = load_histdata(args.histdata)
    pip = 0.0001 if decimals == 5 else 0.1  # FX pip; gold: 10 cents
    e_mid, h_mid = (e_bid + e_ask) / 2, (h_bid + h_ask) / 2
    e_min = minute_last(e_ts, e_mid)

    # 1) measure the HistData clock offset (hours to ADD to get UTC)
    scan = {}
    for hours in range(-12, 13):
        h_min = minute_last(h_local + hours * 3_600_000, h_mid)
        joined = pd.concat([e_min, h_min], axis=1, join="inner").to_numpy()
        if len(joined) > 500:
            scan[hours] = {"minutes": len(joined), "median_abs_diff_pips": float(np.median(np.abs(joined[:, 0] - joined[:, 1])) / pip)}
    best = min(scan, key=lambda k: scan[k]["median_abs_diff_pips"])
    offset_ms, daily = measure_daily_offset(h_local, h_mid, e_min, pip)  # measured per day, no calendar assumption
    rule_ms = eu_summer_offset_ms(h_local)  # EU-DST hypothesis, used only to report disagreements
    day_of_tick = h_local // DAY_MS
    disagree = sorted({pd.Timestamp(int(d), unit="D").strftime("%Y-%m-%d") for d in np.unique(day_of_tick[offset_ms != rule_ms])})
    h_ts = h_local + offset_ms
    order = np.argsort(h_ts, kind="stable")  # a mid-month offset change can reorder ticks at the switch
    h_ts, h_bid, h_ask, h_mid = h_ts[order], h_bid[order], h_ask[order], h_mid[order]

    # 2) restrict both to the common time window
    lo, hi = max(e_ts[0], h_ts[0]), min(e_ts[-1], h_ts[-1])
    em, hm = (e_ts >= lo) & (e_ts <= hi), (h_ts >= lo) & (h_ts <= hi)
    e_ts, e_bid, e_ask, e_mid = e_ts[em], e_bid[em], e_ask[em], e_mid[em]
    h_ts, h_bid, h_ask, h_mid = h_ts[hm], h_bid[hm], h_ask[hm], h_mid[hm]

    # 3) price agreement on the 1-minute grid (minutes where BOTH sources have a tick)
    grid = pd.concat([minute_last(e_ts, e_mid), minute_last(h_ts, h_mid)], axis=1, join="inner")
    grid.columns = ["e", "h"]
    diff = (grid["e"] - grid["h"]).to_numpy() / pip
    contiguous = np.diff(grid.index.to_numpy()) == 1
    ret_e, ret_h = np.diff(grid["e"].to_numpy())[contiguous], np.diff(grid["h"].to_numpy())[contiguous]
    corr = float(np.corrcoef(ret_e, ret_h)[0, 1]) if len(ret_e) > 10 else float("nan")

    # 4) sub-minute lag: 1-second grid, correlation of 1 s mid changes at lags of -5..+5 s
    sec_e = pd.Series(e_mid, index=e_ts // 1000).groupby(level=0).last()
    sec_h = pd.Series(h_mid, index=h_ts // 1000).groupby(level=0).last()
    lag_scan = {}
    for lag in range(-5, 6):
        shifted = sec_h.copy()
        shifted.index = shifted.index + lag
        both = pd.concat([sec_e, shifted], axis=1, join="inner")
        idx = both.index.to_numpy()
        ok = np.diff(idx) == 1
        if ok.sum() > 1000:
            a, b = np.diff(both.iloc[:, 0].to_numpy())[ok], np.diff(both.iloc[:, 1].to_numpy())[ok]
            lag_scan[lag] = float(np.corrcoef(a, b)[0, 1])
    best_lag = max(lag_scan, key=lambda k: lag_scan[k]) if lag_scan else None

    # 5) coverage: minutes with ticks in one source only
    e_minutes, h_minutes = set((e_ts // MIN_MS).tolist()), set((h_ts // MIN_MS).tolist())

    # 6) Exness unexplained gaps: does HistData have ticks inside them?
    gap_rows = []
    if args.gaps:
        year, mon = (int(x) for x in month.split("-"))
        for g in json.loads(args.gaps.read_text(encoding="utf-8"))["gaps"]:
            if g["symbol"] != symbol or g["kind"] not in ("SOURCE_GAP", "INSTRUMENT_GAP"):
                continue
            start = pd.Timestamp(g["start_ms"], unit="ms", tz="UTC")
            if (start.year, start.month) != (year, mon):
                continue
            inside = int(((h_ts > g["start_ms"]) & (h_ts < g["end_ms"])).sum())
            covered = g["start_ms"] >= h_ts[0] and g["end_ms"] <= h_ts[-1]
            gap_rows.append({"kind": g["kind"], "start": iso(g["start_ms"]), "end": iso(g["end_ms"]), "hours": round((g["end_ms"] - g["start_ms"]) / 3.6e6, 2), "histdata_ticks_inside": inside, "inside_histdata_window": bool(covered)})

    # 7) the reverse: HistData holes > 30 min (outside weekends) where Exness has ticks
    reverse = []
    for a, b in gaps_over(h_ts, 30):
        if (b - a) > 40 * 3_600_000:
            continue  # weekend-sized
        inside = int(((e_ts > a) & (e_ts < b)).sum())
        if inside:
            reverse.append({"start": iso(a), "end": iso(b), "hours": round((b - a) / 3.6e6, 2), "exness_ticks_inside": inside})

    result = {
        "symbol": symbol,
        "month": month,
        "pip": pip,
        "histdata_offset_hours_whole_month_scan": best,
        "histdata_offset_applied": "measured per HistData local day (candidates 3..6 h)",
        "histdata_daily_offsets": sorted({v["offset"] for v in daily.values()}),
        "histdata_days_measured": sum(1 for v in daily.values() if v["status"] == "measured"),
        "histdata_days_inherited": sum(1 for v in daily.values() if v["status"] == "inherited"),
        "histdata_offset_changes": [k for k, prev in zip(list(daily)[1:], list(daily)[:-1]) if daily[k]["offset"] != daily[prev]["offset"]],
        "histdata_days_disagreeing_with_eu_dst_rule": disagree,
        "histdata_daily_offset_detail": daily,
        "offset_scan": scan,
        "window_utc": [iso(int(lo)), iso(int(hi))],
        "histdata_backward_timestamp_steps": BACKWARD.get("histdata", 0),
        "rows": {"exness": len(e_ts), "histdata": len(h_ts), "ratio_exness_over_histdata": round(len(e_ts) / max(len(h_ts), 1), 3)},
        "minutes": {"both": len(grid), "exness_only": len(e_minutes - h_minutes), "histdata_only": len(h_minutes - e_minutes)},
        "mid_diff_pips_signed": {"median": float(np.median(diff)), "mean": float(np.mean(diff))},
        "mid_abs_diff_pips": describe(np.abs(diff)),
        "minute_return_correlation": corr,
        "spread_pips": {"exness": describe((e_ask - e_bid) / pip), "histdata": describe((h_ask - h_bid) / pip)},
        "lag_scan_seconds_corr": lag_scan,
        "best_lag_seconds": best_lag,
        "exness_unexplained_gaps": gap_rows,
        "histdata_holes_with_exness_ticks": reverse[:50],
        "histdata_holes_with_exness_ticks_count": len(reverse),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    m = result["mid_abs_diff_pips"]
    print(f"{symbol} {month} offset=+{best}h rows e/h={len(e_ts)}/{len(h_ts)} |mid diff| med={m['median']:.2f} p99={m['p99']:.2f} max={m['max']:.1f} pips corr={corr:.4f} lag={best_lag}s spread med e/h={result['spread_pips']['exness']['median']:.2f}/{result['spread_pips']['histdata']['median']:.2f}")


if __name__ == "__main__":
    main()
