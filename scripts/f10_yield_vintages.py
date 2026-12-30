"""Were the 10-year real yields changed after publication? Old copies of FRED ``DFII10`` (ALFRED vintages) against our Treasury files.

    PYTHONPATH=. python scripts/f10_yield_vintages.py --macro DIR --vintages DIR --out REPORT.json

A vintage missing from ``--vintages`` is downloaded once (public file, no key). Four vintages a year: a value corrected within days of its
publication and before the next vintage is not seen. Exit code 1 when any value differs or is missing.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

from vektorix.backtest.f10_signals import read_real_yield

FIRST = date(2016, 10, 3)
VINTAGES = [date(y, m, d) for y in range(2017, 2027) for m, d in ((2, 3), (5, 5), (8, 4), (11, 3))]
URL = "https://alfred.stlouisfed.org/graph/alfredgraph.csv?id=DFII10&vintage_date={}&cosd=2016-10-01"


def read_vintage(path: Path, day: date) -> dict[date, float]:
    with path.open(newline="") as fh:
        rows = list(csv.reader(fh))
    if rows[0] != ["observation_date", f"DFII10_{day:%Y%m%d}"]:
        raise ValueError(f"{path.name} is not the vintage of {day}: {rows[0]}")
    return {date.fromisoformat(d): float(v) for d, v in rows[1:] if v not in ("", ".")}


def compare(old: dict[date, float], now: dict[date, float]) -> dict[str, list[str]]:
    """Days whose value differs, that only the old copy has, or that only the present file has up to the last day of the old copy."""
    end = max(old)
    return {
        "changed": [str(d) for d in sorted(old.keys() & now.keys()) if abs(old[d] - now[d]) > 1e-9],
        "only_in_vintage": [str(d) for d in sorted(old.keys() - now.keys())],
        "only_in_present_file": [str(d) for d in sorted(now.keys() - old.keys()) if d <= end],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("--macro", "--vintages", "--out"):
        ap.add_argument(k, required=True, type=Path)
    a = ap.parse_args()
    a.vintages.mkdir(parents=True, exist_ok=True)
    now = read_real_yield(a.macro / "treasury_real", FIRST, VINTAGES[-1])
    rows: list[dict[str, Any]] = []
    bad = 0
    for n, day in enumerate(VINTAGES, 1):
        f = a.vintages / f"{day}.csv"
        if not f.exists():
            with urllib.request.urlopen(URL.format(day), timeout=60) as r:
                f.write_bytes(r.read())
            print(f"Progress: {n}/{len(VINTAGES)} {day}", flush=True)
        old = {d: v for d, v in read_vintage(f, day).items() if d >= FIRST}
        diff = compare(old, now)
        bad += sum(map(len, diff.values()))
        rows.append({"vintage": str(day), "values": len(old), "last_day": str(max(old)), **diff,
                     "sha256": hashlib.sha256(f.read_bytes()).hexdigest()})  # fmt: skip
    rep = {"source": URL, "vintages": len(rows), "values_compared": sum(r["values"] for r in rows),
           "distinct_days": len({d for d in now if str(d) <= rows[-1]["last_day"]}), "differences": bad, "rows": rows}  # fmt: skip
    a.out.write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8", newline="\n")
    print({k: v for k, v in rep.items() if k != "rows"})
    return int(bad > 0)


if __name__ == "__main__":
    raise SystemExit(main())
