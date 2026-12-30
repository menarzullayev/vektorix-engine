"""Break the curated-vs-broker tick comparison down into categories and diagnose why ticks do not match.

Usage: python -I broker_tick_breakdown.py CURATED_ROOT SYMBOL BROKER_CSV OUT.json

Read-only. Timestamps are never corrected: the clock offset is only used to decide which ticks are compared.

Every curated tick lands in exactly one category, assigned in this order (each step is one-to-one on what is left):
  A  same bid and ask, timestamp within OFFSET +/- 500 ms
  B  same bid and ask, timestamp further away (within OFFSET +/- 5 s)
  C1 same bid only, within OFFSET +/- 500 ms
  C2 same ask only, within OFFSET +/- 500 ms
  DT no price partner, but a tick at the same moment (OFFSET +/- 15 ms) exists on the other side: same event, other price
  D  no partner at all
The same counts are reported from the broker's side.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import broker_tick_compare as btc  # noqa: E402


def pair(c_t: np.ndarray, c_key: np.ndarray, c_idx: np.ndarray, b_t: np.ndarray, b_key: np.ndarray, b_idx: np.ndarray, offset: float, tol: int) -> tuple[np.ndarray, np.ndarray]:
    """One-to-one pairing of ticks with equal key and |t_c - t_b - offset| <= tol. Returns paired original indices."""
    co = np.lexsort((c_t, c_key))
    bo = np.lexsort((b_t, b_key))
    ck, ct, ci = c_key[co], c_t[co], c_idx[co]
    bk, bt, bi = b_key[bo], b_t[bo], b_idx[bo]
    out_c: list[int] = []
    out_b: list[int] = []
    i = j = 0
    n, m = len(ck), len(bk)
    while i < n and j < m:
        if ck[i] < bk[j]:
            i += 1
        elif ck[i] > bk[j]:
            j += 1
        else:
            d = ct[i] - bt[j] - offset
            if abs(d) <= tol:
                out_c.append(ci[i])
                out_b.append(bi[j])
                i += 1
                j += 1
            elif d < 0:
                i += 1
            else:
                j += 1
    return np.asarray(out_c, dtype=np.int64), np.asarray(out_b, dtype=np.int64)


def pct(x: np.ndarray, qs: tuple[float, ...]) -> dict[str, float]:
    return {f"p{q:g}": float(np.percentile(x, q)) for q in qs} if len(x) else {}


def stream_stats(t: np.ndarray, bid: np.ndarray, ask: np.ndarray) -> dict:
    same_as_prev = (bid[1:] == bid[:-1]) & (ask[1:] == ask[:-1])
    per_ms = pd.Series(t).value_counts()
    gaps = np.diff(t)
    sp = ask - bid
    return {"ticks": int(len(t)), "repeat_of_previous_quote_share": round(float(same_as_prev.mean()), 5),
            "milliseconds_with_more_than_one_tick": int((per_ms > 1).sum()), "max_ticks_in_one_ms": int(per_ms.max()),
            "gap_ms": pct(gaps, (1, 50, 99)), "spread_points": {"min": int(sp.min()), **pct(sp, (50, 90, 95, 99)), "max": int(sp.max()), "mean": round(float(sp.mean()), 3)},
            "last_digit_of_bid": {str(k): int(v) for k, v in sorted(pd.Series(bid % 10).value_counts().items())}}


def main() -> None:
    root, symbol, csv, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
    frame = pd.read_csv(csv, header=None, names=["t", "b", "a"], dtype={"t": np.int64, "b": float, "a": float})
    b_t = frame["t"].to_numpy()
    c_t, c_bid, c_ask, digits = btc.load_curated(root, symbol, int(b_t.min()), int(b_t.max()))
    scale = 10**digits
    b_bid = np.rint(frame["b"].to_numpy() * scale).astype(np.int64)
    b_ask = np.rint(frame["a"].to_numpy() * scale).astype(np.int64)
    offset = btc.estimate_offset(pd.DataFrame({"t": c_t, "b": c_bid, "a": c_ask}), pd.DataFrame({"t": b_t, "b": b_bid, "a": b_ask}))
    assert offset is not None
    big = 10**9
    c_idx, b_idx = np.arange(len(c_t)), np.arange(len(b_t))
    cat_c = np.full(len(c_t), "D", dtype=object)
    cat_b = np.full(len(b_t), "D", dtype=object)
    dts: dict[str, np.ndarray] = {}
    steps = [("A", lambda bid, ask: bid * big + ask, 500), ("B", lambda bid, ask: bid * big + ask, 5000), ("C1", lambda bid, ask: bid, 500), ("C2", lambda bid, ask: ask, 500)]
    for name, key, tol in steps:
        fc, fb = cat_c == "D", cat_b == "D"
        pc, pb = pair(c_t[fc], key(c_bid[fc], c_ask[fc]), c_idx[fc], b_t[fb], key(b_bid[fb], b_ask[fb]), b_idx[fb], offset, tol)
        cat_c[pc] = name
        cat_b[pb] = name
        dts[name] = c_t[pc] - b_t[pb]
    # same moment, different price: pair what is left by time alone (order-preserving, one-to-one)
    fc, fb = np.flatnonzero(cat_c == "D"), np.flatnonzero(cat_b == "D")
    i = j = 0
    tc_pairs: list[int] = []
    tb_pairs: list[int] = []
    while i < len(fc) and j < len(fb):
        d = c_t[fc[i]] - b_t[fb[j]] - offset
        if abs(d) <= 15:
            tc_pairs.append(fc[i])
            tb_pairs.append(fb[j])
            i += 1
            j += 1
        elif d < 0:
            i += 1
        else:
            j += 1
    tc, tb = np.asarray(tc_pairs, dtype=np.int64), np.asarray(tb_pairs, dtype=np.int64)
    cat_c[tc] = "DT"
    cat_b[tb] = "DT"
    dts["DT"] = c_t[tc] - b_t[tb]
    bd = c_bid[tc] - b_bid[tb]
    top = pd.Series(bd).value_counts().head(8)
    same_moment = {"pairs": int(len(tc)), "signed_bid_diff_points_curated_minus_broker": {"mean": round(float(bd.mean()), 3) if len(bd) else None, **pct(bd, (1, 50, 99))},
                   "abs_bid_diff_points": pct(np.abs(bd), (50, 90, 95, 99)), "abs_bid_diff_in_median_spreads": pct(np.abs(bd) / float(np.median(c_ask - c_bid)), (50, 90, 99)),
                   "share_with_equal_spread": round(float(((c_ask[tc] - c_bid[tc]) == (b_ask[tb] - b_bid[tb])).mean()), 4) if len(tc) else None,
                   "most_common_signed_diffs": {str(int(k)): int(v) for k, v in top.items()}}
    n_c, n_b = len(c_t), len(b_t)
    labels = {"A": "same bid and ask, time within offset +/- 500 ms", "B": "same bid and ask, time differs (offset +/- 0.5..5 s)",
              "C1": "only bid equal (offset +/- 500 ms)", "C2": "only ask equal (offset +/- 500 ms)",
              "DT": "tick at the same moment (offset +/- 15 ms) but another price", "D": "no partner at all"}
    cats = {}
    for name in ("A", "B", "C1", "C2", "DT", "D"):
        k = int((cat_c == name).sum())
        cats[name] = {"meaning": labels[name], "curated": k, "share_of_curated": round(k / n_c, 5), "broker": int((cat_b == name).sum()), "share_of_broker": round(int((cat_b == name).sum()) / n_b, 5)}
        if name in dts and len(dts[name]):
            cats[name]["dt_ms_curated_minus_broker"] = {"min": int(dts[name].min()), **pct(dts[name], (1, 50, 99)), "max": int(dts[name].max())}

    # --- what do the unpaired curated ticks look like next to the broker stream? (timestamps shifted only for the lookup)
    d_mask = (cat_c == "D") | (cat_c == "DT")
    look = pd.merge_asof(pd.DataFrame({"t": c_t[d_mask] - int(round(offset)), "cb": c_bid[d_mask], "ca": c_ask[d_mask]}).sort_values("t", kind="stable"),
                         pd.DataFrame({"t": b_t, "tb": b_t, "bb": b_bid, "ba": b_ask}).sort_values("t", kind="stable"), on="t", direction="nearest", tolerance=500)
    have = look.dropna()
    bid_diff = (have["cb"] - have["bb"]).abs().to_numpy()
    spread_same = ((have["ca"] - have["cb"]) == (have["ba"] - have["bb"])).to_numpy()
    unpaired = {"curated_unpaired": int(d_mask.sum()), "with_any_broker_tick_within_500ms": int(len(have)),
                "abs_bid_diff_points_to_nearest_broker_tick": pct(bid_diff, (50, 90, 99)),
                "share_with_same_spread_as_nearest_broker_tick": round(float(spread_same.mean()), 4) if len(have) else None,
                "abs_time_to_nearest_broker_tick_ms": pct((have["t"] - have["tb"]).abs().to_numpy(), (50, 90, 99))}

    # --- does the match rate depend on how busy the second is?
    sec = c_t // 1000
    per_sec = pd.Series(1, index=sec).groupby(level=0).sum()
    rate = per_sec.reindex(sec).to_numpy()
    by_rate = {}
    for lo, hi, tag in ((1, 1, "1 tick/s"), (2, 5, "2-5"), (6, 20, "6-20"), (21, 10**6, ">20")):
        m = (rate >= lo) & (rate <= hi)
        if m.sum():
            by_rate[tag] = {"curated_ticks": int(m.sum()), "category_A_share": round(float((cat_c[m] == "A").mean()), 4)}

    # --- quote-level view: collapse each stream to its quote CHANGES and pair those one-to-one
    def changes(t: np.ndarray, bid: np.ndarray, ask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        keep = np.r_[True, (bid[1:] != bid[:-1]) | (ask[1:] != ask[:-1])]
        return t[keep], (bid * big + ask)[keep]

    cc_t, cc_k = changes(c_t, c_bid, c_ask)
    bc_t, bc_k = changes(b_t, b_bid, b_ask)
    pc, pb = pair(cc_t, cc_k, np.arange(len(cc_t)), bc_t, bc_k, np.arange(len(bc_t)), offset, 500)
    quote_changes = {"curated_changes": int(len(cc_t)), "broker_changes": int(len(bc_t)), "paired": int(len(pc)),
                     "paired_share_of_curated_changes": round(len(pc) / len(cc_t), 5), "paired_share_of_broker_changes": round(len(pc) / len(bc_t), 5)}

    # --- price-path view on a 100 ms grid: last quote in each 100 ms bucket (curated shifted for alignment only)
    def grid(t: np.ndarray, bid: np.ndarray, ask: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame({"g": t // 100, "bid": bid, "ask": ask}).groupby("g").last()

    g = grid(c_t - int(round(offset)), c_bid, c_ask).join(grid(b_t, b_bid, b_ask), how="inner", lsuffix="_c", rsuffix="_b")
    gd = (g["bid_c"] - g["bid_b"]).abs().to_numpy()
    grid_100ms = {"joint_buckets": int(len(g)), "identical_bid_and_ask": round(float(((g["bid_c"] == g["bid_b"]) & (g["ask_c"] == g["ask_b"])).mean()), 5),
                  "abs_bid_diff_points": pct(gd, (50, 90, 99)), "max_abs_bid_diff_points": int(gd.max()) if len(gd) else None}

    # --- what the difference does to bars: M1 bid OHLC from each stream, bars stamped by each stream's own clock
    def m1(t: np.ndarray, bid: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame({"m": t // 60000, "bid": bid}).groupby("m")["bid"].agg(["first", "max", "min", "last"])

    bars = m1(c_t, c_bid).join(m1(b_t, b_bid), how="inner", lsuffix="_c", rsuffix="_b")
    m1_bars = {"joint_bars": int(len(bars)), "curated_bars": int(len(m1(c_t, c_bid))), "broker_bars": int(len(m1(b_t, b_bid)))}
    for col, tag in (("first", "open"), ("max", "high"), ("min", "low"), ("last", "close")):
        dd = (bars[f"{col}_c"] - bars[f"{col}_b"]).to_numpy()
        m1_bars[tag] = {"identical_share": round(float((dd == 0).mean()), 5), "abs_diff_points": pct(np.abs(dd), (90, 99)), "max_abs_diff_points": int(np.abs(dd).max()), "mean_signed_diff_points": round(float(dd.mean()), 4)}
    hb = pd.DataFrame({"h": c_t // 3600000, "bid": c_bid}).groupby("h")["bid"].agg(["max", "min", "last"]).join(
        pd.DataFrame({"h": b_t // 3600000, "bid": b_bid}).groupby("h")["bid"].agg(["max", "min", "last"]), how="inner", lsuffix="_c", rsuffix="_b")
    h1_bars = {"joint_bars": int(len(hb))}
    for col, tag in (("max", "high"), ("min", "low"), ("last", "close")):
        dd = (hb[f"{col}_c"] - hb[f"{col}_b"]).to_numpy()
        h1_bars[tag] = {"identical_share": round(float((dd == 0).mean()), 5), "abs_diff_points": pct(np.abs(dd), (90, 99)), "max_abs_diff_points": int(np.abs(dd).max())}

    result = {"symbol": symbol, "broker_csv": csv.name, "digits": digits, "offset_ms_curated_minus_broker": offset,
              "period_utc": [pd.Timestamp(int(b_t.min()), unit="ms").isoformat(), pd.Timestamp(int(b_t.max()), unit="ms").isoformat()],
              "categories": cats, "curated_stream": stream_stats(c_t, c_bid, c_ask), "broker_stream": stream_stats(b_t, b_bid, b_ask),
              "unpaired_curated_vs_nearest_broker_tick": unpaired, "category_A_share_by_ticks_per_second": by_rate,
              "same_moment_other_price": same_moment, "quote_changes_one_to_one": quote_changes, "last_quote_on_100ms_grid": grid_100ms,
              "m1_bid_bars": m1_bars, "h1_bid_bars": h1_bars}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
