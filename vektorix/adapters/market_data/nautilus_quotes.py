"""Curated Exness Parquet -> NautilusTrader QuoteTick (D-003).

Rules:
* Source row order (`seq`) is the tie-breaker for ticks sharing a timestamp; ties are delivered in that
  order and **no synthetic nanosecond/millisecond offsets are ever added**.
* Prices come from the exact scaled integers (`bid_i`, `ask_i`); ``ts_event == ts_init`` = source time.
* The source has no quote sizes, so a fixed placeholder size is used. It is NOT market data.
* Chunking must never split a group of ticks sharing one timestamp (see `chunk_bounds`).

`nautilus_trader` is an optional dependency and is imported lazily.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

PLACEHOLDER_SIZE = 1  # contracts; the dataset carries no volumes


def read_columns(path: Path) -> tuple[Any, Any, Any]:
    """Return (ts_ns int64, bid_i, ask_i) in source order; asserts `seq` is 0..n-1."""
    table = pq.read_table(path, columns=["ts", "bid_i", "ask_i", "seq"])
    seq = table.column("seq").to_numpy()
    if not (seq == np.arange(len(seq))).all():
        raise ValueError(f"{path.name}: seq is not 0..n-1 (source order lost)")
    ts_ms = table.column("ts").cast(pa.int64()).to_numpy()
    return ts_ms * 1_000_000, table.column("bid_i").to_numpy(), table.column("ask_i").to_numpy()


def chunk_bounds(ts_ns: Any, max_rows: int) -> list[tuple[int, int]]:
    """Row ranges of ~max_rows that never cut through a run of equal timestamps."""
    n = len(ts_ns)
    bounds, start = [], 0
    while start < n:
        stop = min(start + max_rows, n)
        while 0 < stop < n and ts_ns[stop] == ts_ns[stop - 1]:
            stop += 1  # extend to the end of the tie group
        bounds.append((start, stop))
        start = stop
    return bounds


def to_quote_ticks(instrument_id: Any, ts_ns: Any, bid_i: Any, ask_i: Any, decimals: int, rows: tuple[int, int] | None = None) -> list[Any]:
    from nautilus_trader.model.data import QuoteTick
    from nautilus_trader.model.objects import Price, Quantity

    lo, hi = rows if rows else (0, len(ts_ns))
    scale = 10**decimals
    size = Quantity.from_int(PLACEHOLDER_SIZE)
    return [
        QuoteTick(instrument_id, Price(int(bid_i[i]) / scale, decimals), Price(int(ask_i[i]) / scale, decimals), size, size, int(ts_ns[i]), int(ts_ns[i]))
        for i in range(lo, hi)
    ]
