"""Match the independent trades with the stored old trades, trade by trade (source fidelity audit)."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
from pathlib import Path
from typing import NamedTuple

PV = {"EURUSD": 0.01, "GBPUSD": 0.01, "XAUUSD": 0.001}  # USD per point per 0.01 lot


class T(NamedTuple):
    side: int
    t0: int
    entry: int
    sl: int
    lots: int
    t1: int
    exit: int
    why: str
    pnl: float


def rows(p: Path) -> list[list[str]]:
    with gzip.open(p, "rt", encoding="utf-8") as fh:
        return list(csv.reader(fh))


def old_wave1(res: Path, trial: str) -> list[T]:
    stem = f"{trial}.reference.BASE.SWAPCUR"
    ev = [r for r in rows(res / f"{stem}.events.csv.gz") if r[2] in ("ENTRY", "EXIT")]
    swap = {int(r[0]): float(r[4]) for r in rows(res / f"{stem}.costs.csv.gz")}
    out = []
    for a, b in zip(ev[::2], ev[1::2], strict=True):
        s, lots = (1 if a[3] == "L" else -1), int(a[6])
        pnl = s * (int(b[4]) - int(a[4])) * lots * PV[trial[-6:]] + swap[int(b[0])]
        out.append(T(s, int(a[1]), int(a[4]), int(a[5]), lots, int(b[1]), int(b[4]), b[7], pnl))
    return out


def old_wave2(res: Path, trial: str) -> list[T]:
    return [
        T(int(r[4]), int(r[2]), int(r[6]), int(r[10]), int(r[5]), int(r[3]), int(r[7]), r[11], float(r[17]))
        for r in rows(res / f"{trial}.reference.V2S0.SWAPCUR.G90.trades.csv.gz")
    ]


def mine(p: Path) -> list[T]:
    with p.open(encoding="utf-8") as fh:
        return [
            T(int(r["side"]), int(r["entry_ms"]), int(r["entry"]), int(r["sl"]), round(float(r["lots"]) * 100),
              int(r["exit_ms"]), int(r["exit"]), r["why"], float(r["pnl"]))
            for r in csv.DictReader(fh)
        ]  # fmt: skip


def pf(ts: list[T]) -> float:
    loss = -sum(t.pnl for t in ts if t.pnl < 0)
    return round(sum(t.pnl for t in ts if t.pnl > 0) / loss, 4) if loss else float("inf")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mine", type=Path, required=True)
    ap.add_argument("--wave1", type=Path, required=True)
    ap.add_argument("--wave2", type=Path, required=True)
    ap.add_argument("--show", type=int, default=6)
    arg = ap.parse_args()
    for p in sorted(arg.mine.glob("*.csv")):
        trial, reading = p.stem.rsplit(".", 1)
        old = old_wave1(arg.wave1, trial) if trial.startswith("T-") else old_wave2(arg.wave2, trial)
        new = mine(p)
        o, n = {(t.t0, t.side): t for t in old}, {(t.t0, t.side): t for t in new}
        both = sorted(o.keys() & n.keys())
        diff = {
            f: [k for k in both if getattr(o[k], f) != getattr(n[k], f)] for f in ("entry", "sl", "lots", "t1", "exit")
        }
        print(json.dumps({
            "trial": trial, "reading": reading, "old": len(old), "mine": len(new), "same_entry": len(both),
            "only_old": len(o.keys() - n.keys()), "only_mine": len(n.keys() - o.keys()),
            "differs": {f: len(v) for f, v in diff.items()}, "pf_old": pf(old), "pf_mine": pf(new),
            "net_old": round(sum(t.pnl for t in old), 2), "net_mine": round(sum(t.pnl for t in new), 2),
        }))  # fmt: skip
        if reading == "spec":
            for name, d in (("only old", o.keys() - n.keys()), ("only mine", n.keys() - o.keys())):
                for k in sorted(d)[: arg.show]:
                    print("   ", name, (o if name == "only old" else n)[k])
            for k in sorted({k for f in ("entry", "sl", "t1", "exit") for k in diff[f]})[: arg.show]:
                print("    old ", o[k], "\n    mine", n[k])


if __name__ == "__main__":
    main()
