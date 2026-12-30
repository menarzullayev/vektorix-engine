"""Compare the curated (mirror) ticks with the tick history exported from the broker's own MT5 server.

Usage: python -I broker_tick_compare.py CURATED_ROOT SYMBOL BROKER_CSV OUT.json

BROKER_CSV has rows ``time_msc,bid,ask`` (mql5/Export_Ticks.mq5, MqlTick.time_msc of a UTC+0 server). The curated
``ts`` is the timestamp column of the Exness tick archive (UTC). The period is taken from the CSV. Read-only: nothing
is corrected or written back.

Matching is ONE-TO-ONE. A curated tick and a broker tick are the same quote when bid and ask are equal at the
instrument's tick size (integers in points) and their timestamps differ by the common clock offset +/- TOLERANCE_MS.
Within each (bid, ask) value both tick lists are walked in time order with two pointers, so a broker tick is never
used twice and repeated identical quotes are paired in order.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

TOLERANCE_MS = 500


def load_curated(root: Path, symbol: str, first_ms: int, last_ms: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    months = pd.period_range(pd.Timestamp(first_ms, unit="ms"), pd.Timestamp(last_ms, unit="ms"), freq="M")
    parts, digits = [], 5
    for m in months:
        path = root / symbol / f"{m}.parquet"
        if not path.exists():
            continue
        pf = pq.ParquetFile(path)
        digits = int(pf.schema_arrow.metadata[b"vektorix.price_decimals"])
        t = pf.read(columns=["ts", "bid_i", "ask_i"])
        parts.append((t.column("ts").to_numpy().astype("datetime64[ms]").astype(np.int64), t.column("bid_i").to_numpy().astype(np.int64), t.column("ask_i").to_numpy().astype(np.int64)))
    if not parts:
        return np.array([], dtype=np.int64), np.array([], dtype=np.int64), np.array([], dtype=np.int64), digits
    ts = np.concatenate([p[0] for p in parts])
    keep = (ts >= first_ms) & (ts <= last_ms)
    return ts[keep], np.concatenate([p[1] for p in parts])[keep], np.concatenate([p[2] for p in parts])[keep], digits


def estimate_offset(c: pd.DataFrame, b: pd.DataFrame) -> float | None:
    """Median timestamp difference (curated - broker) between nearest ticks carrying the same quote, within 5 s."""
    probe = pd.merge_asof(c.sort_values("t", kind="stable"), b.assign(tb=b["t"]).sort_values("t", kind="stable"), on="t", by=["b", "a"], direction="nearest", tolerance=5000)
    dt = (probe["t"] - probe["tb"]).dropna()
    return float(dt.median()) if len(dt) else None


def one_to_one(c: pd.DataFrame, b: pd.DataFrame, offset: float, tolerance: int = TOLERANCE_MS) -> np.ndarray:
    """Timestamp differences (curated - broker) of the matched pairs; each tick on either side is used at most once."""
    diffs: list[np.ndarray] = []
    b_groups = {key: g["t"].to_numpy() for key, g in b.groupby(["b", "a"], sort=False)}
    for key, g in c.groupby(["b", "a"], sort=False):
        other = b_groups.get(key)
        if other is None:
            continue
        mine = np.sort(g["t"].to_numpy(), kind="stable")
        other = np.sort(other, kind="stable")
        i = j = 0
        out = []
        while i < len(mine) and j < len(other):
            d = mine[i] - other[j] - offset
            if abs(d) <= tolerance:
                out.append(mine[i] - other[j])
                i += 1
                j += 1
            elif d < 0:
                i += 1  # this curated tick has no partner
            else:
                j += 1  # this broker tick has no partner
        if out:
            diffs.append(np.asarray(out, dtype=np.int64))
    return np.concatenate(diffs) if diffs else np.array([], dtype=np.int64)


def spread(bid: np.ndarray, ask: np.ndarray) -> dict[str, float]:
    d = ask - bid
    return {"min": int(d.min()), "p10": float(np.percentile(d, 10)), "median": float(np.median(d)), "mean": round(float(d.mean()), 3), "p90": float(np.percentile(d, 90))}


def compare(root: Path, symbol: str, csv: Path) -> dict:
    frame = pd.read_csv(csv, header=None, names=["t", "b", "a"], dtype={"t": np.int64, "b": float, "a": float})
    result: dict = {"symbol": symbol, "broker_csv": csv.name, "broker_ticks": int(len(frame))}
    if frame.empty:
        result["status"] = "no broker ticks for this period (history not available on the server)"
        return result
    b_ts = frame["t"].to_numpy()
    first_ms, last_ms = int(b_ts.min()), int(b_ts.max())
    c_ts, c_bid, c_ask, digits = load_curated(root, symbol, first_ms, last_ms)
    scale = 10**digits
    b = pd.DataFrame({"t": b_ts, "b": np.rint(frame["b"].to_numpy() * scale).astype(np.int64), "a": np.rint(frame["a"].to_numpy() * scale).astype(np.int64)})
    c = pd.DataFrame({"t": c_ts, "b": c_bid, "a": c_ask})
    result.update({"digits": digits, "tick_size": 10.0**-digits, "curated_ticks": int(len(c)),
                   "period_utc": [pd.Timestamp(first_ms, unit="ms").isoformat(), pd.Timestamp(last_ms, unit="ms").isoformat()],
                   "broker_backward_timestamps": int((np.diff(b_ts) < 0).sum()),
                   "exact_same_millisecond_rows": int(len(pd.merge(c.drop_duplicates(), b.drop_duplicates(), on=["t", "b", "a"])))})
    if c.empty:
        result["status"] = "no curated ticks in this period"
        return result
    offset = estimate_offset(c, b)
    result["estimated_offset_ms_curated_minus_broker"] = offset
    if offset is not None:
        dt = one_to_one(c, b, offset)
        n = int(len(dt))
        result["one_to_one"] = {
            "tolerance_ms_around_offset": TOLERANCE_MS, "matched_pairs": n,
            "curated_unmatched": int(len(c)) - n, "broker_unmatched": int(len(b)) - n,
            "matched_share_of_curated": round(n / len(c), 5), "matched_share_of_broker": round(n / len(b), 5)}
        if n:
            result["one_to_one"]["dt_ms_curated_minus_broker"] = {
                "min": int(dt.min()), "p1": float(np.percentile(dt, 1)), "p10": float(np.percentile(dt, 10)), "p50": float(np.percentile(dt, 50)),
                "p90": float(np.percentile(dt, 90)), "p99": float(np.percentile(dt, 99)), "max": int(dt.max()), "mean": round(float(dt.mean()), 2)}
        # the same matching day by day: does the offset move?
        daily = {}
        for day, g in c.groupby(pd.to_datetime(c["t"], unit="ms").dt.date):
            lo, hi = int(g["t"].min()) - 5000, int(g["t"].max()) + 5000
            bd = b[(b["t"] >= lo) & (b["t"] <= hi)]
            day_offset = estimate_offset(g, bd)
            if day_offset is None:
                daily[str(day)] = {"curated": int(len(g)), "broker": int(len(bd)), "matched": 0, "offset_ms": None}
                continue
            d = one_to_one(g, bd, day_offset)
            daily[str(day)] = {"curated": int(len(g)), "broker": int(len(bd)), "matched": int(len(d)), "matched_share_of_curated": round(len(d) / len(g), 4),
                               "offset_ms": day_offset, "p1_ms": float(np.percentile(d, 1)) if len(d) else None, "p99_ms": float(np.percentile(d, 99)) if len(d) else None}
        result["daily"] = daily

    def sec_mid(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray) -> pd.Series:
        return pd.Series((bid + ask) / 2, index=ts // 1000).groupby(level=0).last()

    s = pd.concat([sec_mid(c_ts, c_bid, c_ask), sec_mid(b_ts, b["b"].to_numpy(), b["a"].to_numpy())], axis=1, join="inner")
    mid_diff = (s.iloc[:, 0] - s.iloc[:, 1]).abs()
    result["one_second_mid_grid"] = {"joint_seconds": int(len(s)), "identical": int((mid_diff == 0).sum()),
                                     "p99_abs_diff_points": float(mid_diff.quantile(0.99)) if len(s) else None, "max_abs_diff_points": float(mid_diff.max()) if len(s) else None}
    result["spread_points"] = {"curated": spread(c_bid, c_ask), "broker": spread(b["b"].to_numpy(), b["a"].to_numpy())}
    return result


def main() -> None:
    root, symbol, csv, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
    result = compare(root, symbol, csv)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    brief = {k: v for k, v in result.items() if k != "daily"}
    print(json.dumps(brief, indent=1))
    for day, v in result.get("daily", {}).items():
        print(day, v)


if __name__ == "__main__":
    main()
