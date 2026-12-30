"""Tick hand-over files for the MT5 side of Gate 2 (no MT5 needed to produce or check them).

``.tk``  fixed 24-byte little-endian records ``int64 time_msc, float64 bid, float64 ask`` with no header, read in
         MQL5 with ``FileReadArray`` into an array of a matching struct and passed to ``CustomTicksReplace``.
``.m1.csv``  M1 bid bars built from the same ticks, for ``CustomRatesReplace`` (the tester drops real ticks that
         disagree with the minute bars, so the bars must come from the ticks themselves).

Nothing is synthesised: no gap filling, no sub-second times for second-resolution months, no re-ordering. Rows are
written in source (``seq``) order and the file is refused if time ever goes backwards, because
``CustomTicksReplace`` does not sort and stops at the first out-of-order tick.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from vektorix.backtest.tick_bars import M1_MS, Bar

TK_DTYPE = np.dtype([("time_msc", "<i8"), ("bid", "<f8"), ("ask", "<f8")])
TK_RECORD_BYTES = 24
_CHUNK = 1_000_000


def digest_arrays(ts_ms: np.ndarray, bid_i: np.ndarray, ask_i: np.ndarray) -> str:
    """Same value as ``cross_engine_fixtures.sequence_digest`` for the rows, computed in chunks."""
    h = hashlib.sha256()
    n = len(ts_ms)
    for start in range(0, n, _CHUNK):
        frame = pd.DataFrame({"t": ts_ms[start:start + _CHUNK], "b": bid_i[start:start + _CHUNK], "a": ask_i[start:start + _CHUNK]})
        text = frame.to_csv(header=False, index=False, lineterminator="\n")
        if start + _CHUNK >= n:
            text = text[:-1]  # the canonical form has no trailing newline
        h.update(text.encode("ascii"))
    return h.hexdigest()


def _check(ts_ms: np.ndarray, bid_i: np.ndarray, ask_i: np.ndarray) -> None:
    if not (len(ts_ms) == len(bid_i) == len(ask_i)):
        raise ValueError("ts, bid and ask must have the same length")
    if len(ts_ms) == 0:
        raise ValueError("no ticks")
    back = np.flatnonzero(np.diff(ts_ms) < 0)
    if len(back):
        i = int(back[0]) + 1
        raise ValueError(f"time goes backwards at row {i}: {int(ts_ms[i])} after {int(ts_ms[i - 1])} ({len(back)} such rows)")
    if (bid_i <= 0).any() or (ask_i <= 0).any():
        raise ValueError("non-positive price")


def write_tk(path: Path, ts_ms: np.ndarray, bid_i: np.ndarray, ask_i: np.ndarray, digits: int) -> dict[str, Any]:
    ts_ms = np.asarray(ts_ms, dtype=np.int64)
    bid_i = np.asarray(bid_i, dtype=np.int64)
    ask_i = np.asarray(ask_i, dtype=np.int64)
    _check(ts_ms, bid_i, ask_i)
    rec = np.empty(len(ts_ms), dtype=TK_DTYPE)
    scale = 10**digits
    rec["time_msc"] = ts_ms
    rec["bid"] = bid_i / scale  # exact integer / power of ten: the nearest double to the decimal price
    rec["ask"] = ask_i / scale
    rec.tofile(path)
    ties = np.diff(np.flatnonzero(np.concatenate(([True], np.diff(ts_ms) != 0, [True]))))
    return {"file": path.name, "bytes": path.stat().st_size, "ticks": len(ts_ms), "digits": digits,
            "first_ms": int(ts_ms[0]), "last_ms": int(ts_ms[-1]), "max_ticks_per_timestamp": int(np.max(ties)),
            "tick_digest": digest_arrays(ts_ms, bid_i, ask_i), "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def read_tk(path: Path, digits: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    size = path.stat().st_size
    if size % TK_RECORD_BYTES:
        raise ValueError(f"{path.name}: size {size} is not a multiple of {TK_RECORD_BYTES}")
    rec = np.fromfile(path, dtype=TK_DTYPE)
    scale = 10**digits
    return rec["time_msc"].copy(), np.rint(rec["bid"] * scale).astype(np.int64), np.rint(rec["ask"] * scale).astype(np.int64)


def bars_np(ts_ms: np.ndarray, bid_i: np.ndarray, ask_i: np.ndarray, frame_ms: int = M1_MS) -> list[Bar]:
    """Vectorised equivalent of ``tick_bars.time_bars`` (bid side, grid origin 0) for whole months."""
    spread = np.asarray(ask_i, dtype=np.int64) - np.asarray(bid_i, dtype=np.int64)
    frame = pd.DataFrame({"open_ms": np.asarray(ts_ms, dtype=np.int64) // frame_ms * frame_ms, "p": bid_i, "s": spread})
    g = frame.groupby("open_ms", sort=True)
    agg = g["p"].agg(["first", "max", "min", "last", "count"]).join(g["s"].agg(["first", "min", "max"]), rsuffix="_s")
    return [Bar(int(k), int(o), int(h), int(lo), int(c), int(n), int(sf), int(smin), int(smax))
            for k, o, h, lo, c, n, sf, smin, smax in agg.itertuples(name=None)]


def ny_close_server_ms_np(ts_ms: np.ndarray) -> np.ndarray:
    """Vectorised ``tick_bars.ny_close_server_ms`` for whole months."""
    wall = pd.to_datetime(np.asarray(ts_ms, dtype=np.int64), unit="ms", utc=True).tz_convert("America/New_York").tz_localize(None)
    return np.asarray(wall.astype("datetime64[ms]").astype("int64")) + 7 * 3_600_000


def write_m1_csv(path: Path, bars: list[Bar], digits: int) -> dict[str, Any]:
    """``time_s,open,high,low,close,tick_volume,spread_first,spread_min,spread_max`` (spreads in points).

    Which spread value MT5 expects in ``MqlRates.spread`` is not stated in the reference, so all three are kept.
    """
    scale = 10**digits
    lines = [f"{b.open_ms // 1000},{b.open / scale:.{digits}f},{b.high / scale:.{digits}f},{b.low / scale:.{digits}f},"
             f"{b.close / scale:.{digits}f},{b.ticks},{b.spread_first},{b.spread_min},{b.spread_max}" for b in bars]
    path.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    return {"file": path.name, "bars": len(bars), "first_s": bars[0].open_ms // 1000, "last_s": bars[-1].open_ms // 1000}


def parquet_to_tk(parquet: Path, out_dir: Path, name: str) -> dict[str, Any]:
    """Convert one curated instrument-month to ``<name>.tk`` + ``<name>.m1.csv``; returns the manifest entry."""
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(parquet)
    meta = pf.schema_arrow.metadata or {}
    digits = int(meta[b"vektorix.price_decimals"])
    table = pf.read(columns=["ts", "bid_i", "ask_i", "seq"])
    seq = table.column("seq").to_numpy().astype(np.int64)
    if len(seq) > 1 and (np.diff(seq) <= 0).any():
        raise ValueError(f"{parquet.name}: rows are not in strictly increasing seq order")
    ts = table.column("ts").to_numpy().astype("datetime64[ms]").astype(np.int64)
    bid = table.column("bid_i").to_numpy().astype(np.int64)
    ask = table.column("ask_i").to_numpy().astype(np.int64)
    out_dir.mkdir(parents=True, exist_ok=True)
    entry = write_tk(out_dir / f"{name}.tk", ts, bid, ask, digits)
    entry["m1"] = write_m1_csv(out_dir / f"{name}.m1.csv", bars_np(ts, bid, ask), digits)
    entry["source"] = parquet.name
    entry["ts_precision"] = meta.get(b"vektorix.ts_precision", b"?").decode()
    entry["pipeline_version"] = meta.get(b"vektorix.pipeline_version", b"?").decode()
    return entry


def read_tick_csv(path: Path, digits: int) -> list[tuple[int, int, int]]:
    """Rows of a ``time_msc,bid,ask`` text file (fixture export, MT5 read-back, tester tick log) in points."""
    scale = 10**digits
    rows = []
    for line in path.read_text(encoding="ascii").splitlines():
        if not line.strip():
            continue
        ts, bid, ask = line.split(",")[:3]
        rows.append((int(ts), round(float(bid) * scale), round(float(ask) * scale)))
    return rows
