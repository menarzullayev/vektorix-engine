"""Run one pre-registered trial (research/TRIAL_REGISTRY.json) with one of the parity-checked implementations.

A trial is a strategy variant on one instrument. This module only maps the registry entry to the implementation's
arguments, loads the ticks, applies the cost scenario and calls ``run``; it holds no trading rule and no tunable
parameter. What is returned and stored is decided by the caller (``scripts/trial_run.py``).
"""

from __future__ import annotations

import hashlib
import importlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.adapters.market_data.exness_ingest import F_DUPLICATE
from vektorix.backtest import costs as cost_model
from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest.data_policy import BLOCK_REASON, POLICIES, GapIndex, block_codes

FRAME_MS = {"M15": 900_000, "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}
CONTRACT = {"EURUSD": 100_000.0, "GBPUSD": 100_000.0, "XAUUSD": 100.0}
MODULE = {"TURTLE": "turtle", "BREAKOUT_TARGETS": "breakout", "NR": "nr", "TROIKA": "troika"}


@dataclass(frozen=True)
class Resolved:
    trial_id: str
    strategy: str  # module prefix: turtle | breakout | nr | troika
    symbol: str
    tf: str
    variant_args: tuple[Any, ...]  # positional arguments of the implementation's Variant (empty for Turtle)


def load_registry(path: Path) -> dict[str, dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    trials = {t["id"]: t for t in data["trials"]}
    if len(trials) != data["trial_count"] or len(trials) != len(data["trials"]):
        raise ValueError("trial registry: ids are not unique or the count does not match")
    return trials


def resolve(trial: dict[str, Any]) -> Resolved:
    """Registry entry -> implementation arguments. Raises on anything it does not recognise."""
    name, v, symbol = trial["strategy"], trial["variant"], trial["instrument"]
    if symbol not in CONTRACT:
        raise ValueError(f"{trial['id']}: unknown instrument {symbol}")
    args: tuple[Any, ...]
    if name == "TURTLE":
        tf, args = v["tf"], ()
        if tf not in ("H4", "D1"):
            raise ValueError(f"{trial['id']}: Turtle timeframe {tf}")
    elif name == "BREAKOUT_TARGETS":
        tf = v["tf"]
        target = {"TP1 (0.5R)": 1, "TP2 (1.0R)": 2, "TP3 (1.5R)": 3}[v["exit"]]
        args = (target,)
    elif name == "NR":
        tf = v["tf"]
        close = {"hard intrabar at box edge": False, "close-based + emergency SL": True}[v["sl"]]
        if v["pending_expiry_bars"] not in (20, None):
            raise ValueError(f"{trial['id']}: expiry {v['pending_expiry_bars']}")
        args = (v["pending_expiry_bars"], close)
    elif name == "TROIKA":
        tf = "H1"
        method = {"D1x8": "D1", "H1x192x24": "H1"}[v["adr"]]
        args = (method, {"TP1 (1xADR)": 1, "TP3 (3xADR)": 3}[v["exit"]])
    else:
        raise ValueError(f"{trial['id']}: unknown strategy {name}")
    if name != "TURTLE" and tf not in ("M15", "H1"):
        raise ValueError(f"{trial['id']}: timeframe {tf}")
    return Resolved(trial["id"], MODULE[name], symbol, tf, args)


def month_range(first: str, last: str) -> list[str]:
    y, m = (int(x) for x in first.split("-"))
    out = []
    while f"{y:04d}-{m:02d}" <= last:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def load_ticks(root: Path, symbol: str, months: list[str]) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """Concatenated ``(ts int64 ms, bid int64, ask int64, digits)`` of the months, in the order given.

    The three result arrays are allocated once from the Parquet row counts and filled month by month, so the peak is
    the result plus one month, not two copies of the result.
    """
    import pyarrow.parquet as pq

    if not months:
        raise ValueError("load_ticks: no months")
    paths = [root / symbol / f"{m}.parquet" for m in months]
    rows = [pq.read_metadata(p).num_rows for p in paths]
    ts, bid, ask = (np.empty(sum(rows), dtype=np.int64) for _ in range(3))
    digits, at = 0, 0
    for path, n_rows in zip(paths, rows, strict=True):
        pf = pq.ParquetFile(path)
        digits = int((pf.schema_arrow.metadata or {})[b"vektorix.price_decimals"])
        t = pf.read(columns=["ts", "bid_i", "ask_i"])
        if t.num_rows != n_rows:
            raise ValueError(f"{path}: metadata says {n_rows} rows, read {t.num_rows}")
        end = at + n_rows
        ts[at:end] = t.column("ts").to_numpy().astype("datetime64[ms]").astype(np.int64)
        bid[at:end] = t.column("bid_i").to_numpy().astype(np.int64)
        ask[at:end] = t.column("ask_i").to_numpy().astype(np.int64)
        at = end
        del t
    return ts, bid, ask, digits


def load_flags(root: Path, symbol: str, months: list[str]) -> np.ndarray:
    """The ``flags`` column (uint16 bit mask, ``exness_ingest.F_*``) of the same months, row for row with ``load_ticks``."""
    import pyarrow.parquet as pq

    paths = [root / symbol / f"{m}.parquet" for m in months]
    rows = [pq.read_metadata(p).num_rows for p in paths]
    out = np.empty(sum(rows), dtype=np.uint16)
    at = 0
    for path, n_rows in zip(paths, rows, strict=True):
        col = pq.ParquetFile(path).read(columns=["flags"]).column("flags").to_numpy()
        if len(col) != n_rows:
            raise ValueError(f"{path}: metadata says {n_rows} rows, read {len(col)}")
        out[at:at + n_rows] = col
        at += n_rows
    return out


def broker_spec_check(path: Path, symbol: str, spec: Any, digits: int) -> dict[str, Any]:
    """Compare the instrument values the strategies use with the broker specification file (SS-05: one source).

    Raises ``ValueError`` on any difference. Fields the file does not know (``null``) cannot be compared; they are
    returned under ``unverified`` so the result file says so instead of implying a check that did not happen.
    """
    inst = json.loads(path.read_text(encoding="utf-8"))["instruments"][symbol]
    pairs = {"contract_size": (spec.contract_size, inst.get("contract_size")), "lot_min": (spec.lot_min, inst.get("volume_min")),
             "lot_max": (spec.lot_max, inst.get("volume_max_day")), "lot_max_night": (spec.lot_max, inst.get("volume_max_night")),
             "lot_step": (spec.lot_step, inst.get("volume_step")), "digits": (digits, inst.get("digits_dataset"))}
    unverified = sorted(k for k, (_, theirs) in pairs.items() if theirs is None)
    wrong = {k: {"code": ours, "broker_spec": theirs} for k, (ours, theirs) in pairs.items() if theirs is not None and float(ours) != float(theirs)}
    if wrong:
        raise ValueError(f"{symbol}: instrument values differ from {path.name}: {wrong}")
    return {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "equal": sorted(set(pairs) - set(unverified)), "unverified": unverified}


def check_window(window: tuple[str, str], months: list[str], trade_from_month: str | None) -> None:
    """Refuse a run whose TRADING months are not inside ``window`` = (first month, last month), both inclusive.

    The trial registry separates in-sample, out-of-sample and hold-out months. Every caller must say which window it
    means; warm-up months before ``trade_from_month`` may precede the window, no month may follow it (D-078).
    """
    lo, hi = window
    start = trade_from_month or months[0]
    if not (lo <= start <= hi and lo <= months[-1] <= hi and months[0] <= start):
        raise PermissionError(f"REFUSED: trading months {start}..{months[-1]} are not inside the allowed window {lo}..{hi}")


NY_CLOCK_BLOCK = 4_000_000


def ny_close_clock(ts: np.ndarray) -> np.ndarray:
    """``mt.ny_close_server_ms_np(ts)`` computed block by block (it is elementwise; the pandas temporaries stay small)."""
    out = np.empty(len(ts), dtype=np.int64)
    for s in range(0, len(ts), NY_CLOCK_BLOCK):
        out[s:s + NY_CLOCK_BLOCK] = mt.ny_close_server_ms_np(ts[s:s + NY_CLOCK_BLOCK])
    return out


def run_trial(res: Resolved, curated: Path, catalog: Path, months: list[str], cost: str, swap: str, engine: str,
              start_balance: float = 10_000.0, gold_heavy_slippage: bool = False, trade_from_month: str | None = None, *,
              window: tuple[str, str], policy: str = "P0", broker_spec: Path | None = None) -> tuple[Any, dict[str, Any]]:
    """Returns the implementation's Log and a small dict of run facts (tick count, digits, scenario name).

    ``window`` (mandatory): the data window the caller is allowed to trade in, see ``check_window``; checked before any
    data is read. ``policy``: data policy P0..P3 (specification 7.6). P3 is NON_CAUSAL and runs on the view without
    ``duplicate`` rows (SS-09); its result must only be used as a veto column (``report_guard``).
    """
    check_window(window, months, trade_from_month)
    if engine not in ("reference", "nautilus"):
        raise ValueError(f"engine {engine}")
    if policy not in POLICIES:
        raise ValueError(f"policy {policy}")
    ref = importlib.import_module(f"vektorix.backtest.{res.strategy}_reference")
    mod = ref if engine == "reference" else importlib.import_module(f"vektorix.backtest.{res.strategy}_nautilus")
    ts, bid, ask, digits = load_ticks(curated, res.symbol, months)
    gap_index = GapIndex.from_catalog(json.loads(catalog.read_text(encoding="utf-8")), res.symbol)
    blocked = None
    dropped = 0
    if policy != "P0":
        flags = load_flags(curated, res.symbol, months)
        if policy == "P3":  # duplicate-free view (SS-09): the rows are exact repeats, bars do not change
            keep = (flags & F_DUPLICATE) == 0
            dropped = int(len(keep) - keep.sum())
            ts, bid, ask, flags = ts[keep], bid[keep], ask[keep], flags[keep]
        blocked = block_codes(policy, flags, ts, gap_index)
        del flags
    sc = cost_model.scenario(cost, swap, res.symbol, gold_heavy_slippage)
    bid, ask = cost_model.stress_ticks(bid, ask, sc.spread_mult, inplace=True)  # the loaded arrays are ours alone
    times, weights = cost_model.rollovers(int(ts[0]), int(ts[-1]))
    costs = cost_model.Costs(sc, times, weights)
    gap = gap_index.in_gap
    extra: dict[str, Any] = {} if blocked is None else {"blocked": blocked}  # P0 calls the modules exactly as before
    spec_args: dict[str, Any] = {"digits": digits, "contract_size": CONTRACT[res.symbol], "start_balance": start_balance}
    if res.strategy == "troika":
        spec_args["sl_buffer"] = 0.20 if res.symbol == "XAUUSD" else 0.0002
    spec = ref.Spec(**spec_args)
    spec_check = None if broker_spec is None else broker_spec_check(broker_spec, res.symbol, spec, digits)
    trade_from = 0
    if trade_from_month is not None:
        first = int(np.datetime64(f"{trade_from_month}-01", "ms").astype(np.int64))
        trade_from = int(np.searchsorted(ts, first, side="left"))
    frame = FRAME_MS[res.tf]
    if res.strategy == "turtle":
        clock = ny_close_clock(ts) if res.tf == "D1" else ts
        log = mod.run(clock, ts, bid, ask, frame, spec, trade_from=trade_from, in_gap=gap, costs=costs, **extra)
    elif res.strategy == "troika":
        log = mod.run(ts, ts, bid, ask, ny_close_clock(ts), ref.Variant(*res.variant_args), spec, trade_from=trade_from, in_gap=gap, costs=costs, **extra)
    else:
        log = mod.run(ts, ts, bid, ask, frame, spec, ref.Variant(*res.variant_args), trade_from=trade_from, in_gap=gap, costs=costs, **extra)
    flagged: dict[str, int] = {}
    if blocked is not None:
        codes, counts = np.unique(blocked[blocked != 0], return_counts=True)
        flagged = {BLOCK_REASON[int(c)]: int(n) for c, n in zip(codes, counts, strict=True)}
    return log, {"ticks": len(ts), "digits": digits, "scenario": sc.name, "first_ms": int(ts[0]), "last_ms": int(ts[-1]), "policy": policy,
                 "policy_flagged_ticks": flagged, "duplicate_rows_dropped": dropped,
                 "broker_spec_check": spec_check, "leverage": spec.leverage}
