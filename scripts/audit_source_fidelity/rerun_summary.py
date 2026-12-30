"""Old and corrected results side by side for the trials re-run by ``rerun_fixed_bars.py``."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
from pathlib import Path


def read(p: Path) -> list[list[str]]:
    with gzip.open(p, "rt", encoding="utf-8") as fh:
        return list(csv.reader(fh))


def drawdown(eq: list[float]) -> float:
    peak, worst = 10_000.0, 0.0
    for e in eq:
        peak = max(peak, e)
        worst = max(worst, (peak - e) / peak)
    return 100 * worst


def wave1(p: Path, dayends: Path, engine: Path) -> tuple[list[float], float]:
    """Net per trade and day-end drawdown, computed by the engine's own ``metrics.load_run``."""
    import numpy as np

    if str(engine) not in sys.path:
        sys.path.insert(0, str(engine))
    from vektorix.backtest import metrics as mx  # type: ignore[attr-defined,unused-ignore]

    meta = json.loads(p.read_text(encoding="utf-8"))
    z = np.load(dayends / f"{meta['symbol']}_x{10 if meta['cost'] == 'BASE' else 15}.npz")
    run = mx.load_run(p, z["ts"], z["bid"], z["ask"])
    return [t.net_usd for t in run.trades], drawdown(list(run.daily_equity))


def wave2(p: Path) -> tuple[list[float], float]:
    stem = p.with_suffix("")
    eq = [float(r[4]) for r in read(Path(f"{stem}.equity.csv.gz"))]
    return [float(r[17]) for r in read(Path(f"{stem}.trades.csv.gz"))], drawdown(eq)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixed", type=Path, required=True)
    ap.add_argument("--stored", type=Path, required=True)
    ap.add_argument("--engine", type=Path, required=True)
    ap.add_argument("--dayends", type=Path, required=True)
    arg = ap.parse_args()
    for p in sorted(arg.fixed.glob("*.json")):
        row: dict[str, object] = {"job": p.stem}
        for tag, q in (("old", arg.stored / p.name), ("fixed", p)):
            net, dd = wave1(q, arg.dayends, arg.engine) if p.name.startswith("T-") else wave2(q)
            loss = -sum(x for x in net if x < 0)
            row[tag] = {
                "trades": len(net), "pf": round(sum(x for x in net if x > 0) / loss, 4),
                "expectancy_usd": round(sum(net) / len(net), 3), "max_dd_pct": round(dd, 2),
            }  # fmt: skip
        same = [json.loads(q.read_text(encoding="utf-8"))["log_sha256"] for q in (arg.stored / p.name, p)]
        row["same_log"] = same[0] == same[1]
        print(json.dumps(row))


if __name__ == "__main__":
    main()
