"""R per trade before and after costs with 95 % intervals, from the journals of ``f9_run.py`` (definitions: FREEZE.json, "reporting").

PYTHONPATH=. python scripts/f9_summary.py OUT_DIR     (reads journal-*-b.jsonl, writes r_summary.json; decides nothing)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest.f9_runner import TRIALS


def interval(x: list[float]) -> list[float]:
    """Mean and the 95 % percentile bootstrap interval of the mean."""
    a = np.asarray(x)
    pick = np.random.default_rng(20261230).integers(0, len(a), (10_000, len(a)))
    return [
        round(float(v), 3) for v in (a.mean(), *np.percentile(a[pick].mean(axis=1), [2.5, 97.5]))
    ]


def before_cost(t: dict[str, Any], gold: bool) -> float:
    """Mid to mid result of the same entry and exit in R; the exit spread is recovered from the slippage booked there."""
    slip = abs(t["exit_booked"] - t["exit_px"])
    exit_spread = slip / 1.5 if gold else 2 * (slip - 10)
    enter = t["entry_px"] - t["side"] * t["spread_entry"] / 2
    leave = t["exit_px"] + t["side"] * exit_spread / 2
    return float(t["side"] * (leave - enter) / t["dist"])


def main() -> int:
    out = Path(sys.argv[1])
    res: dict[str, Any] = {}
    for tid, symbol in TRIALS.items():
        for cap in ("50", "100"):
            rows = [
                json.loads(s) for s in (out / f"journal-{tid}-{cap}-b.jsonl").open(encoding="utf-8")
            ]
            res[f"{tid} ${cap}"] = {
                "trades": len(rows),
                "before_cost_R": interval([before_cost(t, symbol == "XAUUSD") for t in rows]),
                "after_cost_R": interval([t["net_usd"] / t["initial_risk_usd"] for t in rows]),
                "swap_usd": sum(abs(t["swap_usd"]) for t in rows),
            }
    (out / "r_summary.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
