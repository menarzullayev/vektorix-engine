"""Catalogue data gaps in the curated Exness Parquet files. Never fills or alters data.

Usage:
    .venv/Scripts/python.exe scripts/exness_gaps.py --curated D:/.../curated/exness --out D:/.../gaps_catalog.json

Writes:
    gaps_catalog.json  - every gap > 5 min with kind (WEEKEND/DAILY_BREAK/MICRO_GAP/HOLIDAY_CANDIDATE/SOURCE_GAP/INSTRUMENT_GAP)
                         + per-(symbol, month) observed weekend/daily-break UTC hours (calendar evidence, DST visible)
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from vektorix.adapters.market_data.exness_calendar import (
    CALENDAR_VERSION,
    DAILY_BREAK,
    MS_MIN,
    WEEKEND,
    Gap,
    classify_all,
)

MIN_GAP_MS = 5 * MS_MIN


def load_ts_ms(path: Path) -> np.ndarray:
    return pq.read_table(path, columns=["ts"]).column("ts").cast(pa.int64()).to_numpy()


def gaps_in(symbol: str, ts: np.ndarray) -> list[Gap]:
    idx = np.where(np.diff(ts) > MIN_GAP_MS)[0]
    return [Gap(symbol, int(ts[i]), int(ts[i + 1])) for i in idx]


def file_gaps(symbol: str, path: Path) -> list[Gap]:
    return gaps_in(symbol, load_ts_ms(path))


def symbol_gaps(symbol: str, paths: list[Path]) -> tuple[list[Gap], int]:
    """Gaps inside every monthly file AND between consecutive files (last tick of one, first tick of the next).

    Catalogue v1 looked inside each file only, so a gap that crosses a month boundary was missing.
    Returns the gaps and how many of them cross a file boundary.
    """
    out: list[Gap] = []
    crossing = 0
    prev_last: int | None = None
    for path in sorted(paths):
        ts = load_ts_ms(path)
        if len(ts) == 0:
            continue
        if prev_last is not None and int(ts[0]) - prev_last > MIN_GAP_MS:
            out.append(Gap(symbol, prev_last, int(ts[0])))
            crossing += 1
        out.extend(gaps_in(symbol, ts))
        prev_last = int(ts[-1])
    return out, crossing


def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--curated", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    gaps: list[Gap] = []
    months: dict[str, list[str]] = defaultdict(list)
    crossing: dict[str, int] = {}
    by_symbol: dict[str, list[Path]] = defaultdict(list)
    for p in sorted(args.curated.glob("*/*.parquet")):
        by_symbol[p.parent.name].append(p)
        months[p.parent.name].append(p.stem)
    for symbol, paths in sorted(by_symbol.items()):
        found, n_cross = symbol_gaps(symbol, paths)
        gaps.extend(found)
        crossing[symbol] = n_cross
    classified = classify_all(gaps)

    by_kind: Counter[str] = Counter(g.kind for g in classified)
    by_symbol_kind: dict[str, Counter[str]] = defaultdict(Counter)
    for g in classified:
        by_symbol_kind[g.symbol][g.kind] += 1

    # calendar evidence: UTC hour of weekend close/open and of the gold daily break, by month
    evidence: dict[str, dict[str, dict[str, list[int]]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for g in classified:
        s, e = datetime.fromtimestamp(g.start_ms / 1000, tz=UTC), datetime.fromtimestamp(g.end_ms / 1000, tz=UTC)
        ym = s.strftime("%Y-%m")
        if g.kind == WEEKEND:
            evidence[g.symbol][ym]["weekend_close_hour"].append(s.hour)
            evidence[g.symbol][ym]["weekend_open_hour"].append(e.hour)
        elif g.kind == DAILY_BREAK:
            evidence[g.symbol][ym]["daily_break_start_hour"].append(s.hour)
            evidence[g.symbol][ym]["daily_break_end_hour"].append(e.hour)
    observed = {
        sym: {ym: {k: Counter(v).most_common(1)[0][0] for k, v in d.items()} for ym, d in sorted(m.items())}
        for sym, m in evidence.items()
    }

    big = [g for g in classified if g.kind in ("SOURCE_GAP", "INSTRUMENT_GAP") or g.hours >= 2]
    payload = {
        "calendar_version": CALENDAR_VERSION,
        "catalog_version": 2,
        "catalog_note": "v2 adds gaps that cross a monthly file boundary; v1 looked inside each file only",
        "file_boundary_gaps": crossing,
        "min_gap_minutes": 5,
        "policy": "gaps are catalogued only; no forward-fill, no synthetic ticks; backtests treat gaps as no-data",
        "files": {s: len(m) for s, m in months.items()},
        "gaps_total": len(classified),
        "by_kind": dict(by_kind),
        "by_symbol_kind": {s: dict(c) for s, c in by_symbol_kind.items()},
        "observed_calendar": observed,
        "notable_gaps": [
            {"symbol": g.symbol, "kind": g.kind, "start": iso(g.start_ms), "end": iso(g.end_ms), "hours": round(g.hours, 2)}
            for g in sorted(big, key=lambda g: -g.hours)
        ],
        "gaps": [
            {"symbol": g.symbol, "kind": g.kind, "start_ms": g.start_ms, "end_ms": g.end_ms}
            for g in classified
        ],
    }
    args.out.write_text(json.dumps(payload, indent=1, sort_keys=True), encoding="utf-8")
    print(f"gaps={len(classified)} by_kind={dict(by_kind)}")
    for g in payload["notable_gaps"][:15]:
        print(f"  {g['kind']:16s} {g['symbol']} {g['start']} -> {g['end']} ({g['hours']} h)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
