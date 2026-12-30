"""Re-derive every sample of ``docs/crypto/is_samples`` from its raw bars alone: signal numbers, entry price and net result."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from vektorix.backtest.crypto_breakout import TRIALS, costs_for, signals
from vektorix.backtest.crypto_sim import Bars, simulate_trade

root = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/crypto/is_samples")
samples = json.loads((root / "samples.json").read_text())
# the ATR of the pipeline started 14 bars into the whole history, here ~300 bars before the signal: ~1e-10 relative seed error
NET_TOL = 1e-6
worst = {"atr_rel": 0.0, "net_abs": 0.0}
for s in samples:
    p = next(t for t in TRIALS if t.name == s["trial"])
    k = pd.read_parquet(root / f"bars_{s['symbol']}.parquet")
    ms = (
        k["ts"].astype("int64") // {"ns": 1_000_000, "us": 1000, "ms": 1}[k["ts"].dt.unit]
    ).to_numpy()
    m = (ms >= s["bars_from_ms"]) & (ms <= s["bars_to_ms"])
    ms = ms[m]
    bars = Bars(ms, *(k.loc[m, c].to_numpy(float) for c in ("open", "high", "low", "close")))
    assert (np.diff(ms) == 60_000).all(), "bars must be contiguous"
    sig = signals(bars, p)
    j = s["journal"]
    t = int(np.searchsorted(sig.tf.open_ts, s["signal_bar_open_ms"]))
    assert sig.tf.open_ts[t] == s["signal_bar_open_ms"] and sig.side[t] == j["side"], (
        "signal side differs"
    )
    rel = abs(sig.atr[t] / s["atr"] - 1)
    worst["atr_rel"] = max(worst["atr_rel"], rel)
    assert rel < 1e-6, f"ATR differs by {rel}"
    ei = int(np.searchsorted(ms, j["entry_ms"]))
    assert abs(bars.o[ei] - s["raw_entry_open"]) < 1e-9
    dist = p.m * sig.atr[t]
    sl = bars.o[ei] - j["side"] * dist
    tp = None if p.r is None else bars.o[ei] + j["side"] * p.r * dist
    c = costs_for(s["symbol"], 1.0)
    res = simulate_trade(
        bars,
        ei,
        j["side"],
        j["qty"],
        sl,
        tp,
        c,
        p.leverage,
        [f["ts_ms"] for f in s["funding"]],
        [f["rate"] for f in s["funding"]],
        time_exit_i=ei + p.T * p.tf_min,
    )
    worst["net_abs"] = max(worst["net_abs"], abs(res.pnl - j["net_usd"]))
    assert abs(res.pnl - j["net_usd"]) < NET_TOL and res.reason.upper() == j["exit_reason"], (
        s["trial"],
        s["symbol"],
        s["trade_no"],
    )
print(
    f"{len(samples)} samples re-derived from raw bars; worst ATR rel diff {worst['atr_rel']:.2e}, worst net diff {worst['net_abs']:.2e} USD"
)
