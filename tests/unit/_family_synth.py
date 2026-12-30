"""Synthetic inputs for the wave-2 tests: random-walk ticks written as month Parquet files in a temporary folder."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from tests.fixtures import f1_scenarios as s1
from tests.fixtures import f2_scenarios as s2
from tests.fixtures import f3_scenarios as s3
from tests.fixtures import f4_scenarios as s4


def scenario(family: str, start: date, seed: int = 3) -> Any:
    """A random-walk scenario of the family (fixtures of the parity harnesses), big steps so that trades happen."""
    if family == "F1":
        return s1.random_walk(seed, days=40, step=60, start=start)
    if family == "F2":
        return s2.random_walk(seed, days=70, step=60, start=start)
    if family == "F3":
        return s3.random_walk(seed, days=100, step=60, start=start)
    if family == "F4":
        return s4.random_walk(seed, days=90, step=60, start=start)
    raise ValueError(family)


def month_of(ms: int) -> str:
    return str(np.datetime64(int(ms), "ms").astype("datetime64[M]"))


def write_curated(root: Path, symbol: str, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int,
                   flags: np.ndarray | None = None) -> tuple[str, str]:
    """One ``<root>/<symbol>/<YYYY-MM>.parquet`` per month holding ticks, plus the empty months in between. Returns (first, last)."""
    first, last = month_of(int(ts[0])), month_of(int(ts[-1]))
    (root / symbol).mkdir(parents=True, exist_ok=True)
    manifest = root / "INGESTION_MANIFEST.v1.json"
    if not manifest.exists():
        manifest.write_text(json.dumps({"synthetic": True}), encoding="utf-8")
    m_all = (ts.astype("datetime64[ms]").astype("datetime64[M]")).astype(str)
    y, m = int(first[:4]), int(first[5:])
    while f"{y:04d}-{m:02d}" <= last:
        key = f"{y:04d}-{m:02d}"
        sel = m_all == key
        table = pa.table({"ts": pa.array(ts[sel].astype("datetime64[ms]")), "bid_i": pa.array(bid[sel]), "ask_i": pa.array(ask[sel]),
                          "flags": pa.array(np.zeros(int(sel.sum()), dtype=np.uint16) if flags is None else flags[sel].astype(np.uint16))})
        table = table.replace_schema_metadata({b"vektorix.price_decimals": str(digits).encode()})
        pq.write_table(table, root / symbol / f"{key}.parquet")
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return first, last


def weekend_records(ts: np.ndarray, symbol: str) -> list[dict[str, Any]]:
    """A WEEKEND record for every gap of 24 hours or more between two ticks."""
    return [{"symbol": symbol, "kind": "WEEKEND", "start_ms": int(ts[i]), "end_ms": int(ts[i + 1])} for i in np.flatnonzero(np.diff(ts) >= 86_400_000)]


def write_catalog(path: Path, ts: np.ndarray | None = None, symbol: str = "EURUSD", more: dict[str, np.ndarray] | None = None) -> Path:
    """A catalogue file; with ``ts`` every gap of 24 hours or more between two ticks becomes a WEEKEND record of ``symbol`` (``more``: other symbols)."""
    gaps: list[dict[str, Any]] = []
    for sym, stamps in {**({symbol: ts} if ts is not None else {}), **(more or {})}.items():
        gaps += weekend_records(stamps, sym)
    path.write_text(json.dumps({"gaps": gaps}), encoding="utf-8")
    return path


def holey(sc: Any, start: tuple[int, int, int, int], end: tuple[int, int, int, int]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The scenario's ticks without those between two UTC instants ``(y, m, d, hour)``: a market closure in the middle of a week, so that
    a position of a weekly family stays open across it."""
    from datetime import UTC, datetime

    a = int(datetime(*start, tzinfo=UTC).timestamp() * 1000)
    b = int(datetime(*end, tzinfo=UTC).timestamp() * 1000)
    keep = ~((sc.ts >= a) & (sc.ts < b))
    return sc.ts[keep], sc.bid[keep], sc.ask[keep]


def write_rates(path: Path) -> Path:
    """A synthetic policy-rate table (the real one is data/reference/policy_rates.csv): a rate change inside the test period."""
    rows = ["bank,announced,effective,lower,upper,rate,source_url",
            "FED,2015-12-16,2015-12-17,0.25,0.50,,synthetic", "FED,2017-03-15,2017-03-16,0.75,1.00,,synthetic",
            "ECB,2015-12-03,2015-12-09,,,-0.30,synthetic", "ECB,2016-03-10,2016-03-16,,,-0.40,synthetic",
            "BOE,2016-08-04,2016-08-04,,,0.25,synthetic"]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path
