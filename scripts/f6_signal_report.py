"""Signal-level report of an F6 run: R per trade before and after costs with a bootstrap 95 % confidence interval.

    python scripts/f6_signal_report.py RUN_DIR --out signal.json

Reads ``report.json`` and the ``journal-*.jsonl`` files of a ``f6_run.py`` run (use a large account, view a, so that the 20 % stop
and the minimum lot do not shape the sample). Reporting only: it changes no rule and no verdict.

R = USD result / planned stop loss of the trade. Three levels per trade: ``net`` (everything booked), ``gross`` (price move from the fill,
i.e. after the stressed spread, before slippage, swap and commission) and ``precost`` (gross plus the stressed spread paid once; an
approximation, the exit leg of a market exit pays the other half). Bootstrap: percentile, 10 000 resamples of trades, seed 20261230.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

SEED, RESAMPLES = 20261230, 10_000
SYMBOLS = {"EURUSD": (100_000.0, 5), "GBPUSD": (100_000.0, 5), "XAUUSD": (100.0, 3)}


def bootstrap_mean_ci(
    x: np.ndarray, rng: np.random.Generator, n: int = RESAMPLES
) -> tuple[float, float, float]:
    """``(mean, low, high)``: percentile 95 % interval of the mean of ``x`` over resampled trades; NaNs for fewer than 2 trades."""
    if len(x) < 2:
        return (float(x.mean()) if len(x) else float("nan"), float("nan"), float("nan"))
    idx = rng.integers(0, len(x), size=(n, len(x)))
    m = x[idx].mean(axis=1)
    return float(x.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def trade_r(rows: list[dict[str, Any]], symbol: str) -> dict[str, np.ndarray]:
    contract, digits = SYMBOLS[symbol]
    step_value = contract * 0.01 / 10**digits
    risk = np.array([r["initial_risk_usd"] for r in rows], dtype=float)
    ok = risk > 0
    spread_usd = np.array([r["spread_entry"] * r["steps"] * step_value for r in rows], dtype=float)
    gross = np.array([r["gross_usd"] for r in rows], dtype=float)
    net = np.array([r["net_usd"] for r in rows], dtype=float)
    swap_all = np.array([r["swap_usd"] for r in rows], dtype=float)
    if (
        symbol == "XAUUSD"
    ):  # audit 2026-12-30: the W1 model PAYS the gold short, the broker credits 0: a positive swap of a gold short is taken as 0
        swap = np.array([r["swap_usd"] if r["side"] < 0 else 0.0 for r in rows], dtype=float)
        net = net - np.where(swap > 0, swap, 0.0)
    return {
        "net_noswap": (
            (np.array([r["net_usd"] for r in rows], dtype=float) - swap_all) / np.where(ok, risk, 1)
        )[ok],
        "net": (net / np.where(ok, risk, 1))[ok],
        "gross": (gross / np.where(ok, risk, 1))[ok],
        "precost": ((gross + spread_usd) / np.where(ok, risk, 1))[ok],
    }


def summarize(r: dict[str, np.ndarray], rng: np.random.Generator) -> dict[str, object]:
    out: dict[str, object] = {"trades": len(r["net"])}
    for k in ("precost", "gross", "net_noswap", "net"):
        m, lo, hi = bootstrap_mean_ci(r[k], rng)
        out[f"R_{k}"] = {"mean": m, "ci95": [lo, hi]}
    out["win_rate_net_pct"] = float(100 * (r["net"] > 0).mean()) if len(r["net"]) else float("nan")
    return out


BOUNDARIES_MS = {  # starts of 6-month chunks on a weekend: audit 2026-12-30, open positions there were marked at zero floating P/L
    "2022-10-01": 1_664_582_400_000,
    "2023-04-01": 1_680_307_200_000,
    "2023-10-01": 1_696_118_400_000,
}


def open_at_boundaries(rows: list[dict[str, Any]]) -> dict[str, int]:
    return {
        k: sum(1 for r in rows if r["entry_ms"] < t < r["exit_ms"])
        for k, t in BOUNDARIES_MS.items()
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    rep = json.loads((a.run_dir / "report.json").read_text(encoding="utf-8"))
    rng = np.random.default_rng(SEED)
    result: dict[str, object] = {"seed": SEED, "resamples": RESAMPLES, "runs": {}}
    for run_key, run in rep["runs"].items():
        per: dict[str, object] = {}
        pool: dict[str, list[dict[str, Any]]] = {"tp1R": [], "time": []}
        for tid, x in run["trials"].items():
            sym, var = tid.split("-")[1], tid.rsplit("-", 1)[1]
            rows = [
                json.loads(line)
                for line in (a.run_dir / x["journal"]).read_text(encoding="utf-8").splitlines()
            ]
            s = summarize(trade_r(rows, sym), rng)
            s["halted_20pct"] = bool(x["table"]["halted_20pct"])
            s["open_at_weekend_chunk_starts"] = open_at_boundaries(rows)
            per[tid] = s
            pool[var] += [{**r, "_sym": sym} for r in rows]
        for (
            var,
            rows,
        ) in pool.items():  # the three instruments together, per exit variant (tp1R and time share entries: never add them up)
            parts = [
                trade_r([r for r in rows if r["_sym"] == s], s)
                for s in SYMBOLS
                if any(r["_sym"] == s for r in rows)
            ]
            if parts:
                per[f"ALL-{var}"] = summarize(
                    {
                        k: np.concatenate([p[k] for p in parts])
                        for k in ("net", "gross", "precost", "net_noswap")
                    },
                    rng,
                )
        result["runs"][run_key] = per  # type: ignore[index]
    a.out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
