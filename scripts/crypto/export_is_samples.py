"""Export a small, auditable sample of IS trades with the raw 1m bars behind them (open Binance data).

For {CRY8-h1-aggressive, CRY4-h1-l40} x {BTCUSDT, ETHUSDT}, $100, view capped (the IS finalists' accounts): the first trade, the
last 3 trades (no new entry follows a 20 % halt, so these are the last before it), the largest loss and 5 random trades
(``random.Random(42)``). The trial is re-run (deterministic) and must reproduce ``results.json`` exactly before anything is written.

Per trade: the journal row, stop / target levels and the signal numbers of the pipeline (ATR, channel), balance before / after
(realised), day-end equity and drawdown from the peak on the exit day (mark-to-market), the funding instants inside the trade
and the raw 1m bars from ``WARMUP_BARS`` signal bars before the signal bar to the exit bar. The bars of one symbol are stored once
(``bars_<SYMBOL>.parquet``); each sample names its ``[bars_from_ms, bars_to_ms]``.

  python scripts/crypto/export_is_samples.py --is-dir <IS results dir> --out docs/crypto/is_samples
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from vektorix.backtest.crypto_breakout import TRIALS, load_symbol, make_trial_fn, signals
from vektorix.backtest.crypto_sim import MINUTE_MS

PARQUET = r"<PROJECT_ROOT>\data\crypto_binance_um\parquet"
FINALISTS = ("CRY8-h1-aggressive", "CRY4-h1-l40")
SYMBOLS = ("BTCUSDT", "ETHUSDT")
IS_FIRST, IS_LAST = "2020-04-01", "2023-06-30"
WARMUP_BARS = 300  # signal bars; Wilder ATR forgets its seed as (13/14)^300 ~ 2e-10
DAY_MS = 86_400_000


def pick(trades: list[dict]) -> dict[int, list[str]]:
    """Index -> labels. ``trades`` in exit order."""
    out: dict[int, list[str]] = {}

    def add(i: int, label: str) -> None:
        out.setdefault(i, []).append(label)

    add(0, "first")
    for i in range(max(len(trades) - 3, 0), len(trades)):
        add(i, "last3_before_stop")
    add(min(range(len(trades)), key=lambda i: trades[i]["net_usd"]), "largest_loss")
    rest = [i for i in range(len(trades)) if i not in out]
    for i in sorted(random.Random(42).sample(rest, min(5, len(rest)))):
        add(i, "random_seed42")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--is-dir", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    isd, out = Path(a.is_dir), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    results = json.loads((isd / "results.json").read_text())
    data = {s: load_symbol(s, PARQUET) for s in SYMBOLS}
    samples, windows = [], {s: [] for s in SYMBOLS}
    for name in FINALISTS:
        p = next(t for t in TRIALS if t.name == name)
        for sym in SYMBOLS:
            row = next(
                r
                for r in results
                if r["spec"]["trial"] == name
                and r["spec"]["symbols"] == [sym]
                and r["spec"]["balance"] == 100.0
                and r["spec"]["view"] == "capped"
            )
            run = make_trial_fn([data[sym]], p, start_balance=100.0, view="capped")(
                IS_FIRST, IS_LAST
            )
            mine = sorted(
                (dict(t) for t in run.trades), key=lambda t: (t["exit_ms"], t["entry_ms"])
            )
            if [t["net_usd"] for t in mine] != [t["net_usd"] for t in row["trades"]]:
                raise SystemExit(f"re-run of {name} {sym} does not reproduce results.json")
            d, sig = data[sym], signals(data[sym].bars, p)
            ts = d.bars.ts
            eq = [(t, e) for t, e in (run.daily_equity or [])]
            peak, peaks = 100.0, []
            for t, e in eq:
                peak = max(peak, e)
                peaks.append((t, e, peak))
            balance, bal = 100.0, []
            for t in mine:
                bal.append((balance, balance + t["net_usd"]))
                balance += t["net_usd"]
            for i, labels in pick(mine).items():
                t = mine[i]
                ei = int(np.searchsorted(ts, t["entry_ms"]))
                xi = int(
                    np.searchsorted(
                        ts,
                        t["exit_ms"]
                        - (MINUTE_MS - 1 if t["exit_reason"] not in ("TIME", "SL_GAP") else 0),
                    )
                )
                k = int(
                    np.searchsorted(sig.tf.last_1m, ei - 1)
                )  # signal bar closing right before the entry bar
                dist = p.m * float(sig.atr[k])
                entry = float(d.bars.o[ei])
                side = t["side"]
                lo = max(int(sig.tf.open_ts[k]) - WARMUP_BARS * p.tf_min * MINUTE_MS, int(ts[0]))
                hi = int(ts[min(xi, len(ts) - 1)])
                windows[sym].append((lo, hi))
                day = t["exit_ms"] // DAY_MS
                cur = [x for x in peaks if x[0] // DAY_MS <= day]
                last = cur[-1] if cur else (0, 100.0, 100.0)
                fr = [
                    (a_, b_)
                    for a_, b_ in zip(d.funding_ts, d.funding_rate, strict=True)
                    if t["entry_ms"] < a_ <= t["exit_ms"]
                ]
                samples.append(
                    {
                        "trial": name,
                        "symbol": sym,
                        "labels": labels,
                        "trade_no": i + 1,
                        "of": len(mine),
                        "journal": t,
                        "signal_bar_open_ms": int(sig.tf.open_ts[k]),
                        "atr": float(sig.atr[k]),
                        "channel_high": float(np.max(sig.tf.h[k - p.L : k])),
                        "channel_low": float(np.min(sig.tf.l[k - p.L : k])),
                        "signal_close": float(sig.tf.c[k]),
                        "raw_entry_open": entry,
                        "stop_price": entry - side * dist,
                        "target_price": None if p.r is None else entry + side * p.r * dist,
                        "params": {
                            "tf_min": p.tf_min,
                            "L": p.L,
                            "k": p.k,
                            "m": p.m,
                            "r": p.r,
                            "T": p.T,
                            "risk": p.risk,
                            "leverage": p.leverage,
                        },
                        "balance_before": bal[i][0],
                        "balance_after": bal[i][1],
                        "dayend_equity_on_exit_day": last[1],
                        "dayend_peak": last[2],
                        "dayend_dd_pct": 100 * (1 - last[1] / last[2]),
                        "funding": [{"ts_ms": a_, "rate": b_} for a_, b_ in fr],
                        "bars_from_ms": lo,
                        "bars_to_ms": hi,
                    }
                )
    for sym in SYMBOLS:  # one parquet per symbol: union of the sample windows
        k = pd.read_parquet(f"{PARQUET}/{sym}_1m.parquet")
        ms = (
            k["ts"].astype("int64") // {"ns": 1_000_000, "us": 1000, "ms": 1}[k["ts"].dt.unit]
        ).to_numpy()
        keep = np.zeros(len(ms), dtype=bool)
        for lo, hi in windows[sym]:
            keep |= (ms >= lo) & (ms <= hi)
        sub = k.loc[keep, ["ts", "open", "high", "low", "close", "volume"]]
        sub.to_parquet(out / f"bars_{sym}.parquet", index=False, compression="zstd")
    (out / "samples.json").write_text(json.dumps(samples, indent=1))
    for n in ("is_sharpes.json", "is_rank.json"):
        shutil.copyfile(isd / n, out.parent / f"IS_{n}")
    hashes = {
        n: hashlib.sha256((isd / n).read_bytes()).hexdigest()
        for n in ("is_sharpes.json", "is_rank.json")
    }
    (out.parent / "IS_HASHES.json").write_text(
        json.dumps(
            {"files": hashes, "commit": json.loads((isd / "is_rank.json").read_text())["commit"]},
            indent=1,
        )
    )
    print(len(samples), "samples;", {s: len(windows[s]) for s in SYMBOLS}, "windows;", hashes)


if __name__ == "__main__":
    main()
