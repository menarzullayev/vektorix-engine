"""Read-only data-quality census of the IS window (D-104): TIMESTAMPS ONLY.

  is_timestamp_census.py --curated DIR --catalog gaps_catalog_v3.json --months 2017-04:2021-12 --code-version SHA --out FILE.json

Allowed: instrument, timestamp, file identity (name, size, SHA-256) and the gaps between timestamps. Only the ``ts``
column of each Parquet file is read; no price column is opened, no strategy, signal, entry/exit, PnL, equity,
drawdown or any trading metric is computed. Months outside 2016-01 .. 2021-12 are refused before any file is
opened (the OOS / hold-out guard). Every file is hashed before and after the census; the run fails if a hash changed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from vektorix.backtest import f2_windows as w
from vektorix.backtest.trials import month_range

ALLOWED = ("2016-01", "2021-12")
SYMBOLS = ("EURUSD", "GBPUSD", "XAUUSD")
DEFECT_KINDS = ("SOURCE_GAP", "INSTRUMENT_GAP", "SOURCE_TRUNCATION")
EARLY_MARGIN_MS = 30 * 60_000


def guard(months: list[str]) -> list[str]:
    bad = [m for m in months if not ALLOWED[0] <= m <= ALLOWED[1]]
    if bad or not months:
        raise PermissionError(f"REFUSED: months {bad or 'none'} outside {ALLOWED[0]}..{ALLOWED[1]}")
    return months


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=UTC).strftime("%Y-%m-%d %H:%M:%S")


def month_bounds(month: str) -> tuple[int, int]:
    y, m = (int(x) for x in month.split("-"))
    a = datetime(y, m, 1, tzinfo=UTC)
    b = datetime(y + m // 12, m % 12 + 1, 1, tzinfo=UTC)
    return int(a.timestamp()) * 1000, int(b.timestamp()) * 1000


def friday_closes(ts: np.ndarray, month: str, symbol: str) -> list[dict]:
    """Every Friday of the month: last tick at or before the scheduled close and the minutes it is short of it."""
    out = []
    for d in w.month_dates(month):
        if d.weekday() != 4:
            continue
        close = w.scheduled_close_ms(d, symbol)
        day0 = int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp()) * 1000
        k = int(np.searchsorted(ts, close, side="right")) - 1
        last = int(ts[k]) if k >= 0 and ts[k] >= day0 else None
        short = None if last is None else round((close - last) / 60_000, 1)
        out.append({"friday": d.isoformat(), "scheduled_close": iso(close), "last_tick": iso(last) if last else None,
                    "minutes_short": short, "early": last is None or close - last > EARLY_MARGIN_MS})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--curated", required=True)
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--months", required=True)
    ap.add_argument("--code-version", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    first, last = a.months.split(":")
    months = guard(month_range(first, last))
    cur = Path(a.curated)
    files = {(s, m): cur / s / f"{m}.parquet" for s in SYMBOLS for m in months}
    missing = [str(p) for p in files.values() if not p.exists()]
    hashes_before = {f"{s}/{m}": sha256(p) for (s, m), p in files.items() if p.exists()}
    catalog_path = Path(a.catalog)
    catalog_sha = sha256(catalog_path)
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if catalog.get("catalog_version") != 3:
        raise SystemExit("census needs the v3 catalogue (SOURCE_TRUNCATION)")

    rows = []
    for (s, m), p in sorted(files.items()):
        if not p.exists():
            continue
        ts = pq.read_table(p, columns=["ts"]).column("ts").cast(pa.int64()).to_numpy()
        lo, hi = month_bounds(m)
        recs = [g for g in catalog["gaps"] if g["symbol"] == s and lo <= g["start_ms"] < hi]
        kinds = Counter(g["kind"] for g in recs)
        defect_h = sum(g["end_ms"] - g["start_ms"] for g in recs if g["kind"] in DEFECT_KINDS) / 3_600_000
        fr = friday_closes(ts, m, s)
        rows.append({
            "symbol": s, "month": m, "file": p.name, "bytes": p.stat().st_size, "sha256": hashes_before[f"{s}/{m}"],
            "ticks": int(ts.size), "ts_min": iso(int(ts[0])) if ts.size else None, "ts_max": iso(int(ts[-1])) if ts.size else None,
            "monotonic": bool(ts.size < 2 or np.all(np.diff(ts) >= 0)),
            "max_gap_hours": round(float(np.diff(ts).max()) / 3_600_000, 2) if ts.size > 1 else None,
            "gap_kinds": dict(kinds), "defect_records": sum(kinds[k] for k in DEFECT_KINDS),
            "defect_hours": round(defect_h, 2), "fridays": fr, "early_fridays": sum(1 for f in fr if f["early"]),
        })
        del ts
    hashes_after = {f"{s}/{m}": sha256(p) for (s, m), p in files.items() if p.exists()}
    changed = sorted(k for k in hashes_before if hashes_before[k] != hashes_after.get(k))
    out = {
        "kind": "IS timestamp census (D-104): timestamps only, no prices, no trading metric",
        "months": [months[0], months[-1]], "code_version": a.code_version, "run_at": datetime.now(UTC).isoformat(),
        "catalog": {"path": catalog_path.name, "sha256": catalog_sha, "version": catalog.get("catalog_version")},
        "files_missing": missing, "dataset_sha256_before": hashes_before, "dataset_sha256_after": hashes_after,
        "dataset_unchanged": not changed, "rows": rows,
    }
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"{len(rows)} files, missing {len(missing)}, unchanged {not changed}")
    return 0 if not changed else 3


if __name__ == "__main__":
    sys.exit(main())
