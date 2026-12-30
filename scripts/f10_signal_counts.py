"""F10 stage 1: number of entry signals per instrument, 2016-10 .. 2026-10. Counts and costs only, no returns and no P/L.

Usage: python scripts/f10_signal_counts.py --data <curated/exness> --macro <data/macro> --cache <dir> --out <report.json>
"""

from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from vektorix.backtest import f10_signals as f10
from vektorix.backtest.f6_data import (
    DAY_MS,
    FIRST_MONTH,
    LAST_MONTH,
    check_months,
    digits_of,
    load_ticks,
)
from vektorix.backtest.f6_sizing import COST_RISK_MAX, SINGLE_TRADE_LOSS_MAX
from vektorix.backtest.mt5_ticks import ny_close_server_ms_np

SYMBOLS = ("XAUUSD", "EURUSD", "GBPUSD")
MIN_LOT_UNITS = {
    "XAUUSD": 1.0,
    "EURUSD": 1000.0,
    "GBPUSD": 1000.0,
}  # 0.01 lot: USD per 1.0 of price
CAPITALS = (50, 100)
STOPS = (0.5, 1.0, 2.0)  # multiples of ATR20(D1)
NEEDED = 100


def daily(symbol: str, first: str, last: str, data: str, cache: str) -> str:
    """Server-day bars plus the median spread of the day and of its first hour, in price units."""
    out = Path(cache) / f"{symbol}-{first}-{last}-d1.npz"
    if out.exists():
        return str(out)
    root, parts, rep = Path(data), [], {}
    for m in check_months(first, last):
        ts, bid, ask, _ = load_ticks(root, symbol, m, m, rep)
        srv = ny_close_server_ms_np(ts)
        day = srv // DAY_MS
        day = np.where((day + 3) % 7 == 6, day + 1, day)  # early Sunday open belongs to Monday
        df = pd.DataFrame({"day": day, "ts": ts, "bid": bid, "spr": ask - bid})
        g = df.groupby("day", sort=True)
        a = g.agg(
            high=("bid", "max"),
            low=("bid", "min"),
            close=("bid", "last"),
            spr=("spr", "median"),
            n=("bid", "count"),
        )
        in_first_hour = df["ts"] < g["ts"].transform("first") + 3_600_000
        a["spr_open"] = df[in_first_hour].groupby("day")["spr"].median()
        parts.append(a.reset_index())
    # a server day split by a month boundary: the opening hour is in the earlier part, the day median is the one of the longer part
    allp = pd.concat(parts, ignore_index=True)
    longer = allp.sort_values("n").groupby("day")["spr"].last()
    d = allp.groupby("day", sort=True).agg(
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        spr_open=("spr_open", "first"),
    )
    scale = 10.0 ** -digits_of(root, symbol, first)
    np.savez(
        out,
        day=d.index.to_numpy(),
        cleaning=json.dumps(rep),
        spr=longer.loc[d.index].to_numpy() * scale,
        **{c: d[c].to_numpy() * scale for c in ("high", "low", "close", "spr_open")},
    )
    return str(out)


def fit_report(
    symbol: str, b: dict[str, np.ndarray], atr: np.ndarray, idx: list[int], spread: np.ndarray
) -> dict[str, object]:
    """How many of the entries at day indexes ``idx`` stay in view (b), assuming equity = the starting capital."""
    u = MIN_LOT_UNITS[symbol]
    i = np.array(idx)
    a, s = atr[i] * u, spread[i] * u  # USD at 0.01 lot
    rep: dict[str, object] = {
        "atr20_usd_min_p50_max": [round(float(q), 2) for q in np.quantile(a, [0, 0.5, 1])],
        "spread_usd_p50": round(float(np.median(s)), 3),
    }
    for k in STOPS:
        rep[f"spread_share_of_risk_p50_stop_{k}atr"] = round(float(np.median(s / (k * a))), 4)
    for c in CAPITALS:
        cap = SINGLE_TRADE_LOSS_MAX * c
        r: dict[str, object] = {f"stop_{k}atr": int((k * a <= cap + 1e-9).sum()) for k in STOPS}
        k_max = np.sort(cap / a)[::-1]
        if len(i) >= NEEDED:
            r["stop_multiple_at_which_100_fit"] = round(float(k_max[NEEDED - 1]), 3)
        r["spread_share_of_the_3pct_limit_p50"] = round(float(np.median(s / cap)), 3)
        r["entries_with_spread_within_15pct_of_the_limit"] = int((s <= COST_RISK_MAX * cap).sum())
        r["notional_to_equity_p50"] = round(float(np.median(b["close"][i - 1] * u / c)), 1)
        rep[f"${c}"] = r
    return rep


def main() -> None:
    p = argparse.ArgumentParser()
    for k in ("--data", "--macro", "--cache", "--out"):
        p.add_argument(k, required=True)
    a = p.parse_args()
    t0 = time.monotonic()
    Path(a.cache).mkdir(parents=True, exist_ok=True)
    bars: dict[str, dict[str, np.ndarray]] = {}
    with ProcessPoolExecutor(2) as ex:  # 2 workers: RAM limit of the machine
        jobs = {s: ex.submit(daily, s, FIRST_MONTH, LAST_MONTH, a.data, a.cache) for s in SYMBOLS}
        for n, (s, j) in enumerate(jobs.items(), 1):
            with np.load(j.result()) as d:
                bars[s] = {k: d[k] for k in d.files}
            print(
                f"Progress: {n}/{len(SYMBOLS)} {s}, elapsed {time.monotonic() - t0:.0f}s",
                flush=True,
            )
    y = f10.read_real_yield(Path(a.macro) / "treasury_real", date(2016, 10, 1), date(2026, 10, 31))
    usd = {
        s: pd.Series(np.log(bars[s]["close"]), index=bars[s]["day"]) for s in ("EURUSD", "GBPUSD")
    }
    epoch = date(1970, 1, 1)
    rep: dict[str, object] = {
        "window": [FIRST_MONTH, LAST_MONTH],
        "yield_days": len(y),
        "assumption": "equity = starting capital",
        "cleaning": {s: json.loads(str(bars[s]["cleaning"])) for s in SYMBOLS},
        "instruments": {},
    }
    for s in SYMBOLS:
        b = bars[s]
        atr = f10.atr(b["high"], b["low"], b["close"], 20)
        out: dict[str, object] = {"d1_bars": len(b["day"])}
        for freq in ("weekly", "daily"):
            wk = freq == "weekly"
            # two values before one entry day (market closed in between): only the later one is acted on
            by_entry = {f10.entry_day(d, wk, b["day"]): d for d in sorted(y)}
            yy = {d: y[d] for d in by_entry.values()}
            ch = f10.changes(yy, wk)
            prev = [min(yy)] + [d for d, _ in ch[:-1]]
            rows = []  # (entry index, yield side, dollar agrees, |change|)
            for (d, x), d0 in zip(ch, prev, strict=True):
                i = f10.entry_day(d, wk, b["day"])
                if i is None or np.isnan(atr[i]):
                    continue
                # dollar change over the same interval, from closes known at the entry
                up = -sum(
                    float(v.loc[: (d - epoch).days].iloc[-1] - v.loc[: (d0 - epoch).days].iloc[-1])
                    for v in usd.values()
                )
                rows.append((i, int(np.sign(x)), bool(x * up > 0), abs(x)))
            idx = [r[0] for r in rows]
            if len(set(idx)) != len(idx):
                raise ValueError("two signals on one entry day")
            sets = {
                "every_change": [i for i, sd, _, _ in rows if sd],
                "sign_flip": [idx[j] for j in f10.flips([r[1] for r in rows])],
                "usd_agrees": [i for i, sd, ok, _ in rows if sd and ok],
                "usd_agrees_sign_flip": [
                    idx[j] for j in f10.flips([r[1] if r[2] else 0 for r in rows])
                ],
                "change_ge_10bp": [i for i, _, _, m in rows if m >= 0.0999],
            }
            res: dict[str, object] = {
                "decision_points": len(rows),
                "values_merged": 0 if wk else len(y) - len(yy),
                "unchanged": sum(1 for r in rows if r[1] == 0),
            }
            for name, ii in sets.items():
                yrs = 1970 + b["day"][ii].astype("datetime64[D]").astype("datetime64[Y]").astype(
                    int
                )
                res[name] = {
                    "entries": len(ii),
                    "by_year": {
                        int(k): int(v)
                        for k, v in zip(*np.unique(yrs, return_counts=True), strict=True)
                    },
                    **fit_report(s, b, atr, ii, b["spr_open"] if wk else b["spr"]),
                }
            out[freq] = res
        rep["instruments"][s] = out  # type: ignore[index]
    Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(f"done, elapsed {time.monotonic() - t0:.0f}s")


if __name__ == "__main__":
    main()
