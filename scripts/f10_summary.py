"""R per trade before and after costs with 95 % intervals, long and short apart, and gold simply held, for a finished F10 run.

    PYTHONPATH=. python scripts/f10_summary.py --out-dir OUT --curated DIR --rates policy_rates.csv --w1-m-file w1_m_final.json

Definitions: FREEZE.json, "reporting" (written before the run). Reads the journals of ``f10_run.py``, writes ``r_summary.json``, decides
nothing.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f10_runner as run
from vektorix.backtest import w1_swap
from vektorix.backtest import walk_forward as wf


def interval(x: list[float]) -> list[float] | None:
    """Mean and the 95 % percentile bootstrap interval of the mean."""
    if not x:
        return None
    a = np.asarray(x)
    pick = np.random.default_rng(20261230).integers(0, len(a), (10_000, len(a)))
    return [round(float(v), 3) for v in (a.mean(), *np.percentile(a[pick].mean(axis=1), [2.5, 97.5]))]


def before_cost(t: dict[str, Any]) -> float:
    """Mid to mid result of the same entry and exit in R; the exit spread is recovered from the slippage booked there (1.5 x spread)."""
    exit_spread = abs(t["exit_booked"] - t["exit_px"]) / 1.5
    enter = t["entry_px"] - t["side"] * t["spread_entry"] / 2
    leave = t["exit_px"] + t["side"] * exit_spread / 2
    return float(t["side"] * (leave - enter) / t["dist"])


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "trades": len(rows),
        "net_usd": round(math.fsum(t["net_usd"] for t in rows), 2),
        "swap_usd": round(math.fsum(t["swap_usd"] for t in rows), 2),
        "win_rate_pct": round(100 * sum(t["net_usd"] > 0 for t in rows) / len(rows), 1) if rows else None,
        "before_cost_R": interval([before_cost(t) for t in rows]),
        "after_cost_R": interval([t["net_usd"] / t["initial_risk_usd"] for t in rows]),
    }


def held(close: np.ndarray, swap: float) -> dict[str, float]:
    """Gold bought once with the whole deposit (no leverage) at the first daily close and held to the last; ``swap`` per ounce."""
    equity = close / close[0]
    daily = np.diff(equity) / equity[:-1]
    return {
        "first_close": float(close[0]),
        "last_close": float(close[-1]),
        "return_pct": round(100 * float(equity[-1] - 1), 1),
        "return_pct_after_swap": round(100 * float(equity[-1] - 1 + swap / close[0]), 1),
        "max_dd_pct_daily_closes": round(100 * float(np.max(1 - equity / np.maximum.accumulate(equity))), 1),
        "sharpe_annual": round(float(daily.mean() / daily.std(ddof=1)) * math.sqrt(252), 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("--out-dir", "--curated", "--rates", "--w1-m-file"):
        ap.add_argument(k, required=True, type=Path)
    a = ap.parse_args()
    res: dict[str, Any] = {"trials": {}}
    for tid in run.TRIALS:
        for cap in ("50", "100"):
            for view in ("a", "b"):
                rows = [json.loads(s) for s in (a.out_dir / f"journal-{tid}-{cap}-{view}.jsonl").open(encoding="utf-8")]
                res["trials"][f"{tid} ${cap} {view}"] = {
                    "all": summary(rows),
                    "long": summary([t for t in rows if t["side"] > 0]),
                    "short": summary([t for t in rows if t["side"] < 0]),
                }
    first, last = wf.span_ms(*run.WINDOW)
    bars = run.daily_bars(a.curated, run.SYMBOL, *run.WINDOW)
    close = bars["close"].to_numpy(dtype=float) / 10**run.SPEC.digits
    m, source = w1_swap.load_m_file(a.w1_m_file)
    w1 = w1_swap.W1Config(w1_swap.PolicyRates.from_csv(a.rates), m, source)
    costs = w1_swap.W1Costs(cost_model.scenario("SS06A", "SWAP0", run.SYMBOL), *cost_model.rollovers(first, last), w1, run.SYMBOL)
    swap = costs.swap_for(1, first, last - 1, 1, 1.0, round(close[0]))[1]
    res["gold_held"] = held(close, swap)
    (a.out_dir / "r_summary.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
