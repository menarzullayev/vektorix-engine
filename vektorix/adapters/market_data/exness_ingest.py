"""Exness monthly tick ZIP -> curated Parquet (D-019/D-020, data-quality hardening).

Principles (all enforced by tests):
* The raw ZIP is never modified or extracted to disk; the CSV is streamed as text.
* **No row is ever removed.** Duplicates, outliers, noise and holiday ticks are *flagged*, so the
  curated layer can always be reconciled to the raw layer (rows_raw == parquet rows).
* Raw prices are kept exactly (float64 parsed from the text) next to scaled integers
  (price * 10**decimals) used for exact comparison; the difference is reported as a flag.
* Timestamp precision is *dataset metadata* (``second`` vs ``millisecond``) - never silently mixed.
* Ingestion is idempotent: output is keyed by the source SHA-256 + pipeline version.
* The source is marked ``unverified_source`` until its provenance and terms are resolved.

Flags are advisory; backtests choose their own filter policy (e.g. exclude F_SPREAD_OUTLIER).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

PIPELINE_VERSION = "5"  # v5: single in-file text-style switch (bare<->dot0) is reconstructed and recorded; v4: per-file style; v3: seq, ties, round-trip
SOURCE_NAME = "exness_mirror"  # ticks.ex2archive.com - official status UNVERIFIED
EXPECTED_COLUMNS = ["Exness", "Symbol", "Timestamp", "Bid", "Ask"]
MAX_CSV_BYTES = 4 * 1024**3
FILE_RE = re.compile(r"^Exness_(?P<sym>[A-Z]+)_(?P<year>\d{4})_(?P<month>\d{2})\.zip$")

# --- flag bits (uint16) ------------------------------------------------------
F_DUPLICATE = 1  # exact repeat of an earlier (ts, bid, ask) row
F_FLOAT_NOISE = 2  # raw float differs from the on-grid price by < 1e-9 (representation noise)
F_OFF_GRID = 4  # raw price is not on the instrument's price grid (> 1e-9 away)
F_SPREAD_OUTLIER = 8  # spread > K x the median spread of the same session in the same file
F_JUMP_OUTLIER = 16  # |mid change| over <=5 min exceeds the instrument's jump threshold
F_CROSSED = 32  # bid > ask
F_NON_MONOTONIC = 64  # timestamp earlier than the previous row
F_HOLIDAY_WINDOW = 128  # Dec 24 12:00 UTC .. Jan 1 end (thin-liquidity heuristic)

FLAG_NAMES = {
    F_DUPLICATE: "duplicate",
    F_FLOAT_NOISE: "float_noise",
    F_OFF_GRID: "off_grid",
    F_SPREAD_OUTLIER: "spread_outlier",
    F_JUMP_OUTLIER: "jump_outlier",
    F_CROSSED: "crossed",
    F_NON_MONOTONIC: "non_monotonic",
    F_HOLIDAY_WINDOW: "holiday_window",
}

# --- sessions (uint8, UTC) ---------------------------------------------------
S_CLOSED, S_ASIA, S_LONDON, S_OVERLAP, S_NY, S_ROLLOVER = 0, 1, 2, 3, 4, 5


@dataclass(frozen=True)
class Spec:
    symbol: str
    decimals: int  # price grid = 10**-decimals
    spread_k: float = 8.0
    jump_rel: float = 0.002


SPECS: dict[str, Spec] = {
    "EURUSD": Spec("EURUSD", 5),
    "GBPUSD": Spec("GBPUSD", 5),
    "XAUUSD": Spec("XAUUSD", 3),
}


def epoch_ms(ts: Any) -> Any:
    """Unit-safe epoch milliseconds (pandas 3 may parse to datetime64[us], not [ns])."""
    return ((ts - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta(milliseconds=1)).to_numpy(dtype="int64")


def parse_timestamps(raw: Any) -> Any:
    stripped = raw.str.removesuffix("Z")
    try:
        return pd.to_datetime(stripped, format="%Y-%m-%d %H:%M:%S.%f", utc=True)
    except (ValueError, TypeError):
        return pd.to_datetime(stripped, format="mixed", utc=True)


def classify_sessions(ts: Any) -> Any:
    hour = ts.dt.hour.to_numpy()
    dow = ts.dt.day_of_week.to_numpy()
    session = np.select(
        [hour >= 23, hour < 7, hour < 12, hour < 16, hour < 21],
        [S_ASIA, S_ASIA, S_LONDON, S_OVERLAP, S_NY],
        default=S_ROLLOVER,  # 21:00-22:59 UTC
    )
    closed = (dow == 5) | ((dow == 6) & (hour < 21)) | ((dow == 4) & (hour >= 22))
    return np.where(closed, S_CLOSED, session).astype("uint8")


def holiday_window(ts: Any) -> Any:
    month, day, hour = ts.dt.month.to_numpy(), ts.dt.day.to_numpy(), ts.dt.hour.to_numpy()
    return ((month == 12) & (day >= 25)) | ((month == 12) & (day == 24) & (hour >= 12)) | ((month == 1) & (day == 1))


def find_gaps(ts: Any, ts_ms: Any, *, min_minutes: float = 30.0) -> dict[str, Any]:
    """Gaps longer than ``min_minutes``, split into expected (weekend / daily rollover) and not."""
    dt = np.diff(ts_ms)
    idx = np.where(dt > min_minutes * 60_000)[0]
    unexplained: list[dict[str, Any]] = []
    for i in idx:
        start, end, hours = ts.iloc[i], ts.iloc[i + 1], float(dt[i]) / 3_600_000
        weekend = start.day_of_week == 4 and end.day_of_week in (6, 0) and hours <= 72
        rollover = start.hour >= 20 and hours <= 1.25
        if not (weekend or rollover):
            unexplained.append(
                {"start": start.isoformat(), "end": end.isoformat(), "hours": round(hours, 2), "weekday": start.day_name()}
            )
    return {
        "gaps_gt30min_total": len(idx),
        "gaps_unexplained_count": len(unexplained),
        "gaps_unexplained_hours": round(sum(g["hours"] for g in unexplained), 2),
        "gaps_unexplained": unexplained[:25],
    }


def compute_flags(
    ts_ms: Any, bid: Any, ask: Any, spec: Spec, session: Any, holiday: Any
) -> tuple[Any, Any, Any]:
    """Return (flags uint16, bid_int int32, ask_int int32). Never drops rows."""
    scale = 10.0**spec.decimals
    bid_i, ask_i = np.rint(bid * scale), np.rint(ask * scale)
    if max(float(np.abs(bid_i).max()), float(np.abs(ask_i).max())) >= 2**31:
        raise ValueError("scaled price exceeds int32 - wrong decimals for this instrument?")
    bid_back, ask_back = bid_i / scale, ask_i / scale
    d_bid, d_ask = np.abs(bid - bid_back), np.abs(ask - ask_back)
    off_grid = (d_bid > 1e-9) | (d_ask > 1e-9)
    noise = ((bid != bid_back) | (ask != ask_back)) & ~off_grid

    dup = pd.DataFrame({"t": ts_ms, "b": bid, "a": ask}).duplicated().to_numpy()
    crossed = bid > ask
    non_mono = np.zeros(len(ts_ms), dtype=bool)
    non_mono[1:] = np.diff(ts_ms) < 0

    spread = ask - bid
    median_by_session = pd.Series(spread).groupby(session).transform("median").to_numpy()
    spread_out = (median_by_session > 0) & (spread > spec.spread_k * median_by_session)

    mid = (bid + ask) / 2
    rel = np.zeros(len(mid))
    dt = np.zeros(len(mid))
    rel[1:] = np.abs(np.diff(mid)) / mid[:-1]
    dt[1:] = np.diff(ts_ms)
    jump = (rel > spec.jump_rel) & (dt >= 0) & (dt <= 300_000)

    flags = (
        dup * F_DUPLICATE
        + noise * F_FLOAT_NOISE
        + off_grid * F_OFF_GRID
        + spread_out * F_SPREAD_OUTLIER
        + jump * F_JUMP_OUTLIER
        + crossed * F_CROSSED
        + non_mono * F_NON_MONOTONIC
        + holiday * F_HOLIDAY_WINDOW
    ).astype("uint16")
    return flags, bid_i.astype("int32"), ask_i.astype("int32")


INT_STYLE_BARE, INT_STYLE_DOT0, INT_STYLE_MIXED, INT_STYLE_NONE = "bare", "dot0", "mixed", "none"


def detect_int_style(price_text: Any, values: Any) -> str:
    """How the source writes integer-valued prices: ``1065`` (bare), ``1065.0`` (dot0) or both (mixed).

    The Exness gold files switched from bare to dot0 between 2024-01 and 2024-05, so the style is a
    per-file property (stored in the meta) rather than a global rule.
    """
    is_int = np.asarray(values == np.floor(values))
    has_dot = price_text.str.contains(".", regex=False).to_numpy()
    dot, bare = bool((is_int & has_dot).any()), bool((is_int & ~has_dot).any())
    if dot and bare:
        return INT_STYLE_MIXED
    if dot:
        return INT_STYLE_DOT0
    return INT_STYLE_BARE if bare else INT_STYLE_NONE  # none: no integer-valued price in the column


def combine_int_styles(bid_style: str, ask_style: str) -> str:
    """One style per file; disagreeing columns (or any mixed column) make the file ``mixed``."""
    seen = {bid_style, ask_style} - {INT_STYLE_NONE}
    if not seen:
        return INT_STYLE_BARE  # irrelevant: nothing to format differently
    return seen.pop() if len(seen) == 1 else INT_STYLE_MIXED


INT_STYLE_SWITCH = "switch"  # exactly one bare<->dot0 change inside the file (see find_style_switch)
DAY_MS = 86_400_000


def find_style_switch(columns: list[tuple[Any, Any]], ts_ms: Any) -> dict[str, Any] | None:
    """Locate a single change of integer-price text style inside one file, or return None.

    ``columns`` is [(price_text, float_values), ...] for Bid and Ask. All integer-valued tokens of both
    columns are ordered by row; a switch is accepted only when the style changes exactly once and the
    two styles are separated by at least one row (a row where Bid is bare and Ask is dot0 is rejected).
    The exact change instant is unknown between the last old-style and the first new-style row; the
    UTC day boundary is preferred when it lies in that interval (INFERENCE: the source re-exported by
    day), otherwise the first new-style row. The round-trip check proves the rule row by row.
    """
    rows, kinds = [], []
    for text, values in columns:
        idx = np.where(np.asarray(values == np.floor(values)))[0]
        rows.append(idx)
        kinds.append(text.str.contains(".", regex=False).to_numpy()[idx].astype(int))  # 1 = dot0, 0 = bare
    all_rows, all_kinds = np.concatenate(rows), np.concatenate(kinds)
    if len(all_rows) == 0:
        return None
    order = np.argsort(all_rows, kind="stable")
    r, k = all_rows[order], all_kinds[order]
    changes = np.where(k[1:] != k[:-1])[0]
    if len(changes) != 1:
        return None
    c = int(changes[0])
    last_before, first_after = int(r[c]), int(r[c + 1])
    if last_before >= first_after:
        return None
    boundary_row = int(np.searchsorted(ts_ms, (int(ts_ms[first_after]) // DAY_MS) * DAY_MS, side="left"))
    on_boundary = last_before < boundary_row <= first_after
    return {
        "seq": boundary_row if on_boundary else first_after,
        "before": INT_STYLE_DOT0 if k[c] else INT_STYLE_BARE,
        "after": INT_STYLE_DOT0 if k[c + 1] else INT_STYLE_BARE,
        "last_row_before": last_before,
        "first_row_after": first_after,
        "basis": "utc_day_boundary" if on_boundary else "first_row_of_new_style",
    }


def format_price(values: Any, style: str = INT_STYLE_BARE, switch: dict[str, Any] | None = None) -> Any:
    """Text of float64 prices: shortest round-trip repr; integer-valued prices follow the file's style.

    With ``switch`` rows before ``switch["seq"]`` use ``switch["before"]`` and the rest ``switch["after"]``.
    A plain ``mixed`` file cannot be reconstructed without a per-row marker, so it is rebuilt as bare and
    the resulting mismatches are reported (the file FAILs honestly instead of hiding the difference).
    """
    text = values.astype(str)
    bare = text.str.removesuffix(".0")
    if switch is not None:
        pre = text if switch["before"] == INT_STYLE_DOT0 else bare
        post = text if switch["after"] == INT_STYLE_DOT0 else bare
        mixed = np.where(np.arange(len(text)) < switch["seq"], pre.to_numpy(), post.to_numpy())
        return pd.Series(mixed)
    return text if style == INT_STYLE_DOT0 else bare


def format_ts(ts_ms: Any) -> Any:
    """Epoch ms -> the CSV timestamp text ("YYYY-MM-DD HH:MM:SS.mmmZ")."""
    text = pd.to_datetime(ts_ms, unit="ms", utc=True).strftime("%Y-%m-%d %H:%M:%S.%f")
    return pd.Index(text).str.slice(0, 23) + "Z"


def roundtrip_mismatches(
    original: Any, ts_ms: Any, bid: Any, ask: Any, style: str = INT_STYLE_BARE, switch: dict[str, Any] | None = None
) -> dict[str, int]:
    """Count rows where text rebuilt from the stored values differs from the original CSV text."""
    return {
        "ts": int((format_ts(ts_ms).to_numpy() != original["Timestamp"].to_numpy()).sum()),
        "bid": int((format_price(pd.Series(bid), style, switch).to_numpy() != original["Bid"].to_numpy()).sum()),
        "ask": int((format_price(pd.Series(ask), style, switch).to_numpy() != original["Ask"].to_numpy()).sum()),
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _paths(out_dir: Path, symbol: str, year: str, month: str) -> tuple[Path, Path]:
    base = out_dir / symbol / f"{year}-{month}"
    return base.with_suffix(".parquet"), base.with_suffix(".meta.json")


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def ingest_zip(zip_path: Path, out_dir: Path, *, force: bool = False) -> tuple[dict[str, Any], str]:
    """Ingest one monthly ZIP. Returns (meta, action) with action in {"ingested", "skipped"}."""
    match = FILE_RE.match(zip_path.name)
    if not match:
        raise ValueError(f"unexpected file name: {zip_path.name}")
    symbol, year, month = match["sym"], match["year"], match["month"]
    if symbol not in SPECS:
        raise ValueError(f"no instrument spec for {symbol}")
    spec = SPECS[symbol]
    parquet_path, meta_path = _paths(out_dir, symbol, year, month)
    source_sha = _sha256(zip_path)

    if not force and parquet_path.exists() and meta_path.exists():
        cached = json.loads(meta_path.read_text(encoding="utf-8"))
        if (
            cached.get("source_sha256") == source_sha
            and cached.get("pipeline_version") == PIPELINE_VERSION
            and cached.get("parquet_bytes") == parquet_path.stat().st_size
        ):
            return dict(cached), "skipped"

    with zipfile.ZipFile(zip_path) as zf:
        infos = zf.infolist()
        if len(infos) != 1 or not infos[0].filename.lower().endswith(".csv"):
            raise ValueError(f"{zip_path.name}: expected exactly one .csv member")
        if infos[0].file_size > MAX_CSV_BYTES:
            raise ValueError(f"{zip_path.name}: declared CSV size {infos[0].file_size} too large")
        csv_bytes = infos[0].file_size
        with zf.open(infos[0]) as fh:
            df = pd.read_csv(fh, dtype=str)
    if list(df.columns) != EXPECTED_COLUMNS:
        raise ValueError(f"{zip_path.name}: unexpected columns {list(df.columns)}")
    if (df["Symbol"] != symbol).any():
        raise ValueError(f"{zip_path.name}: Symbol column does not match file name ({symbol})")
    if df.empty:
        raise ValueError(f"{zip_path.name}: no ticks")

    ts = parse_timestamps(df["Timestamp"])
    ts_ms = epoch_ms(ts)
    ms_share = float(df["Timestamp"].str.endswith(".000Z").mean())
    ts_precision = "second" if ms_share >= 0.999 else "millisecond"
    bid = df["Bid"].astype("float64").to_numpy()
    ask = df["Ask"].astype("float64").to_numpy()
    int_style = combine_int_styles(detect_int_style(df["Bid"], bid), detect_int_style(df["Ask"], ask))
    int_switch = None
    if int_style == INT_STYLE_MIXED:
        int_switch = find_style_switch([(df["Bid"], bid), (df["Ask"], ask)], ts_ms)
        if int_switch is not None:
            int_style = INT_STYLE_SWITCH
    session = classify_sessions(ts)
    flags, bid_i, ask_i = compute_flags(ts_ms, bid, ask, spec, session, holiday_window(ts))

    schema_meta = {
        b"vektorix.source": SOURCE_NAME.encode(),
        b"vektorix.unverified_source": b"true",
        b"vektorix.pipeline_version": PIPELINE_VERSION.encode(),
        b"vektorix.ts_precision": ts_precision.encode(),
        b"vektorix.source_sha256": source_sha.encode(),
        b"vektorix.price_decimals": str(spec.decimals).encode(),
        b"vektorix.int_price_text_style": int_style.encode(),
        b"vektorix.int_style_switch": json.dumps(int_switch or {}, sort_keys=True).encode(),
    }
    table = pa.table(
        {
            "ts": pa.array(ts_ms, pa.int64()).cast(pa.timestamp("ms", tz="UTC")),
            "bid_raw": pa.array(bid, pa.float64()),
            "ask_raw": pa.array(ask, pa.float64()),
            "bid_i": pa.array(bid_i, pa.int32()),
            "ask_i": pa.array(ask_i, pa.int32()),
            "flags": pa.array(flags, pa.uint16()),
            "session": pa.array(session, pa.uint8()),
            "seq": pa.array(np.arange(len(ts_ms), dtype="uint32"), pa.uint32()),  # source row order (ties within a second)
        }
    ).replace_schema_metadata(schema_meta)
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = parquet_path.with_suffix(".parquet.tmp")
    pq.write_table(table, tmp, compression="zstd", compression_level=3, row_group_size=1_000_000)
    os.replace(tmp, parquet_path)

    stored = pq.read_table(parquet_path, columns=["ts", "bid_raw", "ask_raw", "seq"]).to_pandas()
    stored_ms = epoch_ms(stored["ts"])
    roundtrip = roundtrip_mismatches(df, stored_ms, stored["bid_raw"].to_numpy(), stored["ask_raw"].to_numpy(), int_style, int_switch)
    seq_ok = bool((stored["seq"].to_numpy() == np.arange(len(stored))).all())
    tie_counts: Any = np.unique(ts_ms, return_counts=True)[1]
    tie_rows = int((tie_counts - 1).sum())
    flag_counts = {name: int(((flags & bit) != 0).sum()) for bit, name in FLAG_NAMES.items()}
    rows = len(flags)
    outliers = int(((flags & (F_SPREAD_OUTLIER | F_JUMP_OUTLIER)) != 0).sum())
    gaps = find_gaps(ts, ts_ms)
    reasons: list[str] = []
    if flag_counts["crossed"] or flag_counts["non_monotonic"] or any(roundtrip.values()) or not seq_ok:
        status = "FAIL"
        reasons.append("crossed quotes, non-monotonic timestamps or failed CSV round-trip")
    else:
        status = "OK"
        for cond, why in (
            (flag_counts["duplicate"], "duplicate rows"),
            (flag_counts["off_grid"], "prices off the instrument grid"),
            (outliers, "spread/jump outliers"),
            (gaps["gaps_unexplained_count"], "unexplained data gaps"),
            (ts_precision == "second", "second-resolution timestamps"),
            (int_style == INT_STYLE_SWITCH, "source integer-price text format changed inside the file"),
        ):
            if cond:
                status = "WARN"
                reasons.append(why)
    prior = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta: dict[str, Any] = {
        "file": zip_path.name,
        "symbol": symbol,
        "year": int(year),
        "month": int(month),
        "source": SOURCE_NAME,
        "unverified_source": True,
        "pipeline_version": PIPELINE_VERSION,
        "source_sha256": source_sha,
        "zip_bytes": zip_path.stat().st_size,
        "csv_bytes": csv_bytes,
        "parquet_bytes": parquet_path.stat().st_size,
        "rows_raw": rows,
        "rows_dedup": rows - flag_counts["duplicate"],
        "ts_min": ts.iloc[0].isoformat(),
        "ts_max": ts.iloc[-1].isoformat(),
        "ts_precision": ts_precision,
        "ts_ms_share": round(1.0 - ms_share, 6),
        "ts_distinct": len(tie_counts),
        "ts_tie_rows": tie_rows,  # rows sharing a timestamp with an earlier row (order = seq)
        "max_rows_per_ts": int(tie_counts.max()),
        "roundtrip_mismatch": roundtrip,  # text rebuilt from the Parquet values vs original CSV text
        "int_price_text_style": int_style,
        "int_style_switch": int_switch,  # {seq, before, after, basis, ...} when the source changed format mid-file
        "seq_ok": seq_ok,
        "price_decimals": spec.decimals,
        "flag_counts": flag_counts,
        "outlier_rows": outliers,
        "status": status,
        "reasons": reasons,
        **gaps,
        "ingested_at": prior.get("ingested_at") or datetime.now(UTC).isoformat(timespec="seconds"),
    }
    _atomic_write(meta_path, json.dumps(meta, indent=2, sort_keys=True).encode("utf-8"))
    return meta, "ingested"


def build_manifest(out_dir: Path, manifest_path: Path) -> dict[str, Any]:
    """Aggregate per-file metas into one deterministic manifest (idempotent)."""
    metas = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(out_dir.glob("*/*.meta.json"))]
    metas.sort(key=lambda m: (m["symbol"], m["year"], m["month"]))
    by_status: dict[str, int] = {}
    by_precision: dict[str, int] = {}
    for m in metas:
        by_status[m["status"]] = by_status.get(m["status"], 0) + 1
        by_precision[m["ts_precision"]] = by_precision.get(m["ts_precision"], 0) + 1
    manifest = {
        "pipeline_version": PIPELINE_VERSION,
        "source": SOURCE_NAME,
        "provenance_status": "unverified_source",
        "files": len(metas),
        "rows_raw": sum(m["rows_raw"] for m in metas),
        "rows_dedup": sum(m["rows_dedup"] for m in metas),
        "zip_bytes": sum(m["zip_bytes"] for m in metas),
        "csv_bytes": sum(m["csv_bytes"] for m in metas),
        "parquet_bytes": sum(m["parquet_bytes"] for m in metas),
        "by_status": by_status,
        "by_ts_precision": by_precision,
        "entries": metas,
    }
    payload = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
    if not manifest_path.exists() or manifest_path.read_bytes() != payload:
        _atomic_write(manifest_path, payload)
    return manifest
