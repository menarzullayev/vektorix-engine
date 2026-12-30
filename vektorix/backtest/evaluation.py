"""Acceptance table of the in-sample wave (research/IS_EVALUATION_PROTOCOL.md, sections 2, 3 and 5).

Turns the result files of ``scripts/trial_run.py --mode full`` (one folder: ``res/<job>.json`` plus the three ``.csv.gz``
logs, ``_runner/state/<job>.json``) into per-trial gates G0..G8, the wave-level controls (SPA, PBO, DSR) and the tables
of the report. Everything here is a pure function of the files it is given: no clock, no global state, no tick data (the
day-end quotes come from small caches written by ``build_dayends``, a separate step) and no randomness except seeded
generators (``derive_seed``).

Definitions (acceptance view = engine ``reference`` x SS06A x SWAPCUR x policy P0, no heavy gold slippage):

* G0 integrity   runner state ``done``; ``error`` null; result file names its own job; the three log files exist, their
                 row counts and SHA-256 equal the JSON, the combined ``log_sha256`` is recomputed; cost reconciliation
                 residual <= 1e-9 AND the cost-model recomputation (swap weight, swap, commission, fixed slip) matches.
                 A trial passes G0 only if EVERY job its gates use (acceptance, SS06B, P2 and P3) passes; every failure is
                 collected per job, nothing is raised.
* G1 sample      number of trades >= 200.
* G2 PF          profit factor >= 1.2 (no loss and at least 200 trades: +inf, passes, flagged).
* G3 SS-06B      expectancy (mean net USD per trade) > 0 in the P0 x SS06B x SWAPCUR job.
* G4 drawdown    max equity drawdown (day-end mark-to-market, percent of the running peak) <= 20.
* G5 CI          lower end of the 95% stationary-bootstrap interval of the expectancy (2.5% order statistic, 10 000
                 replicates by default, block = Politis-White of the net-USD series, floor 5) > 0.
* G6 data        ``report_guard.data_sensitivity`` on P0 and P2 (both SS06A x SWAPCUR) and, when present, the P3 veto.
* G7 plateau     family = registered trials with the same strategy and instrument (all variants, the trial itself
                 included), acceptance-view numbers: median PF >= 1.0 AND at least half of the members with expectancy > 0.
* G8 Monte Carlo per-trade return fractions ``net / balance before the trade`` resampled with the SAME block as G5
                 (10 000 paths by default), compounded; 95th percentile of the path drawdown <= 30% AND
                 P(path drawdown >= 50%) < 1%.

Label: the first gate that fails (G0..G8, in order) names the trial; all columns are computed anyway. Wave level: SPA
(``spa_decision``, alpha 0.05, ``p_consistent``), PBO < 0.3 (CSCV, 16 blocks, Sharpe), DSR > 0.95 per trial (N = number of
registered trials, variance of the per-day Sharpes of all columns). A trial that passes G0..G8 is a candidate; it is a
FINALIST only if SPA passes, PBO passes and its DSR passes, otherwise ``NOT PROVEN``.

Seeds: ``derive_seed(salt, trial_id, purpose)`` = first 8 bytes (big endian) of SHA-256 of ``"salt|trial_id|purpose"``;
purposes ``G5`` and ``G8`` per trial, ``("WAVE", "SPA")`` for the wave. Nothing depends on the order of evaluation.

``metrics.load_run`` refuses a log file with zero rows (its reader sees one empty line; metrics.py:531-538), which is what a
trial without trades writes. ``load_run_checked`` below follows the same steps with a reader that accepts empty files.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from vektorix.backtest import costs as cost_model
from vektorix.backtest import metrics as mx
from vektorix.backtest import report_guard as rg
from vektorix.backtest import selection_stats as ss

SCHEMA = "is_evaluation/1"
START_BALANCE = 10_000.0
GATES = ("G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8")
GATE_NAMES = {"G0": "integrity", "G1": "sample", "G2": "profit factor", "G3": "SS-06B", "G4": "drawdown",
              "G5": "confidence interval", "G6": "data stability", "G7": "plateau", "G8": "Monte Carlo risk"}
GATE_LABEL = {"G0": "UNEXPLAINED", "G1": "INSUFFICIENT SAMPLE", "G2": "REJECTED", "G3": "REJECTED", "G4": "REJECTED",
              "G5": "NOT PROVEN", "G6": "DATA-SENSITIVE", "G7": "NO PLATEAU", "G8": "REJECTED"}
LABEL_CLASS = {"NO PLATEAU": "REJECTED"}  # protocol: "NO PLATEAU (REJECTED)"

MIN_TRADES = 200
MIN_PF = 1.2
MAX_EQUITY_DD_PCT = 20.0
CI_LEVEL = 0.95
MIN_BLOCK = 5
MIN_BOOT_OBS = 20  # Politis-White needs 20 observations
G7_MIN_MEDIAN_PF = 1.0
MC_MAX_DD95 = 0.30
MC_DD_RUIN = 0.50
MC_MAX_P_RUIN = 0.01
N_BOOT_DEFAULT = 10_000
SPA_ALPHA = 0.05
PBO_BLOCKS = 16
PBO_MAX = 0.3
DSR_MIN = 0.95
_CHUNK_CELLS = 4_000_000  # bootstrap matrix cells per chunk (the chunking is part of the seeded stream)

STRATEGY_MODULE = {"TURTLE": "turtle", "BREAKOUT_TARGETS": "breakout", "NR": "nr", "TROIKA": "troika"}
_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


class IncompleteResultSet(RuntimeError):
    """Jobs required for the acceptance view are missing and ``allow_incomplete`` was not given."""

    def __init__(self, missing: Sequence[str]) -> None:
        super().__init__(f"{len(missing)} required jobs are missing, e.g. {list(missing[:3])}")
        self.missing = list(missing)


# ---------------------------------------------------------------------------------------------------------------------
# views, job names, parameters


@dataclass(frozen=True, order=True)
class View:
    """One cost x swap x policy view of a trial (the job-name suffix of ``scripts/make_trial_manifest.py``)."""

    engine: str = "reference"
    cost: str = "SS06A"
    swap: str = "SWAPCUR"
    policy: str = "P0"
    gold_heavy: bool = False

    def label(self) -> str:
        parts = [self.engine, self.cost, self.swap]
        if self.gold_heavy:
            parts.append("GOLDHEAVY")
        if self.policy != "P0":
            parts.append(self.policy)
        return ".".join(parts)


def job_name(trial: str, view: View) -> str:
    return f"{trial}.{view.label()}"


def required_views(engine: str = "reference") -> dict[str, View]:
    """The four views that the gates read: acceptance, SS06B (G3), P2 (G6) and P3 (G6 veto)."""
    acc = View(engine=engine)
    return {"acceptance": acc, "ss06b": replace(acc, cost="SS06B"), "p2": replace(acc, policy="P2"), "p3": replace(acc, policy="P3")}


@dataclass(frozen=True)
class Params:
    n_boot: int = N_BOOT_DEFAULT
    seed_salt: str = ""
    expect_window: str = "is"  # the registry window every job must name
    engine: str = "reference"
    start_balance: float = START_BALANCE
    trade_from: str | None = None  # YYYY-MM; default: the first month of ``expect_window``
    allow_incomplete: bool = False
    n_trials: int | None = None  # DSR N; default: the number of registered trials (60)


def derive_seed(salt: str, trial_id: str, purpose: str) -> int:
    """Deterministic 64-bit seed: first 8 bytes (big endian) of SHA-256 of ``salt|trial_id|purpose`` (UTF-8)."""
    digest = hashlib.sha256(f"{salt}|{trial_id}|{purpose}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------------------------------------------------
# registry


@dataclass(frozen=True)
class Registry:
    sha256: str
    trials: tuple[dict[str, Any], ...]  # sorted by id
    windows: dict[str, str]

    def ids(self) -> list[str]:
        return [t["id"] for t in self.trials]

    def families(self) -> dict[tuple[str, str], list[str]]:
        out: dict[tuple[str, str], list[str]] = {}
        for t in self.trials:
            out.setdefault((t["strategy"], t["instrument"]), []).append(t["id"])
        return out


def load_registry(path: Path) -> Registry:
    raw = json.loads(path.read_text(encoding="utf-8"))
    trials = sorted(raw["trials"], key=lambda t: t["id"])
    ids = [t["id"] for t in trials]
    if len(set(ids)) != len(ids) or raw.get("trial_count") != len(ids):
        raise ValueError("trial registry: ids are not unique or the count does not match")
    if any("." in i for i in ids):
        raise ValueError("trial registry: a trial id contains '.', job names would be ambiguous")
    return Registry(file_sha256(path), tuple(trials), dict(raw["windows"]))


def window_bounds(windows: Mapping[str, str], name: str) -> tuple[str, str]:
    if name not in windows or name == "tier":
        raise ValueError(f"{name!r} is not a data window of the registry")
    lo, hi = windows[name].split(" ")[0].split("..")
    return lo, hi


def month_start_ms(month: str) -> int:
    if not _MONTH.fullmatch(month):
        raise ValueError(f"month must be YYYY-MM, got {month!r}")
    return int(datetime(int(month[:4]), int(month[5:]), 1, tzinfo=UTC).timestamp()) * 1000


def month_range(first: str, last: str) -> list[str]:
    for m in (first, last):
        if not _MONTH.fullmatch(m):
            raise ValueError(f"month must be YYYY-MM, got {m!r}")
    out: list[str] = []
    y, mo = int(first[:4]), int(first[5:])
    while f"{y:04d}-{mo:02d}" <= last:
        out.append(f"{y:04d}-{mo:02d}")
        y, mo = (y, mo + 1) if mo < 12 else (y + 1, 1)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# day-end quote caches (the only step that reads tick data)


@dataclass(frozen=True)
class DayEnds:
    """Last quote of every New-York-17:00 day of a symbol, widened by the spread multiplier of a cost scenario."""

    symbol: str
    spread_mult: float
    first_month: str
    last_month: str
    ts: NDArray[np.int64]
    bid: NDArray[np.int64]
    ask: NDArray[np.int64]
    day: NDArray[np.int64]  # NY-close day number, the key that aligns instruments in the wave matrix
    sha256: str = ""


def mult_tag(mult: float) -> str:
    tenths = round(mult * 10)
    if abs(tenths - mult * 10) > 1e-9 or tenths <= 0:
        raise ValueError(f"spread multiplier {mult} is not a multiple of 0.1")
    return f"x{tenths}"


def dayends_path(root: Path, symbol: str, mult: float) -> Path:
    return root / "dayends" / f"{symbol}_{mult_tag(mult)}.npz"


def save_dayends(path: Path, de: DayEnds) -> str:
    """Write the cache (arrays + a small JSON header); returns the SHA-256 of the file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    head = json.dumps({"symbol": de.symbol, "spread_mult": de.spread_mult, "first_month": de.first_month,
                       "last_month": de.last_month}, sort_keys=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as fh:
        np.savez(fh, ts=de.ts, bid=de.bid, ask=de.ask, day=de.day, head=np.array(head))
    tmp.replace(path)
    return file_sha256(path)


def load_dayends(path: Path) -> DayEnds:
    with np.load(path, allow_pickle=False) as z:
        head = json.loads(str(z["head"]))
        ts, bid, ask, day = (np.asarray(z[k], dtype=np.int64) for k in ("ts", "bid", "ask", "day"))
    if not (len(ts) == len(bid) == len(ask) == len(day)):
        raise ValueError(f"{path.name}: arrays of different length")
    return DayEnds(head["symbol"], float(head["spread_mult"]), head["first_month"], head["last_month"], ts, bid, ask, day,
                   file_sha256(path))


def build_dayends(curated: Path, symbol: str, mult: float, months: Sequence[str], window: tuple[str, str]) -> DayEnds:
    """Day-end quotes of ``symbol`` over ``months``; reads ONLY ``curated/<symbol>/<month>.parquet`` of those months.

    ``window`` = (first month, last month) the caller is allowed to read, both inclusive. Every month must be inside it
    and the list must be the contiguous range from its first to its last month; otherwise ``PermissionError`` /
    ``ValueError`` before any file is opened. The spread is widened with ``costs.stress_ticks`` (as the run does) and
    the day ends are taken month by month; a day that spans two month files keeps the quote of the later file.
    """
    from vektorix.backtest import mt5_ticks as mt
    from vektorix.backtest import trials

    months = list(months)
    if not months:
        raise ValueError("no months")
    lo, hi = window
    for m in (*months, lo, hi):
        if not _MONTH.fullmatch(m):
            raise ValueError(f"month must be YYYY-MM, got {m!r}")
    outside = [m for m in months if not lo <= m <= hi]
    if outside:
        raise PermissionError(f"REFUSED: months {outside[:3]} are outside the window {lo}..{hi}")
    if months != month_range(months[0], months[-1]):
        raise ValueError("months must be a contiguous ascending range")
    ts_parts: list[NDArray[np.int64]] = []
    bid_parts: list[NDArray[np.int64]] = []
    ask_parts: list[NDArray[np.int64]] = []
    day_parts: list[NDArray[np.int64]] = []
    for m in months:
        ts, bid, ask, _ = trials.load_ticks(curated, symbol, [m])
        bid, ask = cost_model.stress_ticks(bid, ask, mult)
        e_ts, e_bid, e_ask = mx.day_ends_from_ticks(ts, bid, ask, "ny17")
        e_day = np.asarray(mt.ny_close_server_ms_np(e_ts) // mx.DAY_MS, dtype=np.int64)
        if day_parts and len(e_day) and day_parts[-1][-1] == e_day[0]:  # the day continues in this month: later quote wins
            for part in (ts_parts, bid_parts, ask_parts, day_parts):
                part[-1] = part[-1][:-1]
        ts_parts.append(e_ts)
        bid_parts.append(e_bid)
        ask_parts.append(e_ask)
        day_parts.append(e_day)
    return DayEnds(symbol, float(mult), months[0], months[-1], np.concatenate(ts_parts).astype(np.int64),
                   np.concatenate(bid_parts).astype(np.int64), np.concatenate(ask_parts).astype(np.int64),
                   np.concatenate(day_parts).astype(np.int64))


# ---------------------------------------------------------------------------------------------------------------------
# loading and integrity of one result file (gate G0)


@dataclass
class JobResult:
    name: str
    trial: str | None
    view: View | None
    failures: list[str]
    metrics: dict[str, Any] | None = None
    reconciliation: dict[str, Any] | None = None
    max_loss_fraction: float | None = None
    log_sha256: str | None = None
    files: dict[str, str] = field(default_factory=dict)
    net_usd: NDArray[np.float64] | None = None  # acceptance view only
    day_keys: list[int] = field(default_factory=list)  # acceptance view only
    daily_returns: list[float] = field(default_factory=list)  # acceptance view only

    @property
    def usable(self) -> bool:
        return not self.failures and self.metrics is not None


@dataclass
class _Context:
    root: Path
    registry: Registry
    params: Params
    trade_from_ms: int
    trade_from_month: str
    accept: View
    dayends: dict[tuple[str, float], DayEnds | None] = field(default_factory=dict)

    def get_dayends(self, symbol: str, mult: float) -> DayEnds | None:
        key = (symbol, mult)
        if key not in self.dayends:
            path = dayends_path(self.root, symbol, mult)
            self.dayends[key] = load_dayends(path) if path.exists() else None
        return self.dayends[key]


def _read_lines(path: Path) -> list[str]:
    """The rows of a ``trial_run`` log file (``"\\n".join(rows) + "\\n"``); an empty log has zero rows."""
    with gzip.open(path, "rt", encoding="ascii", newline="") as fh:
        text = fh.read()
    body = text[:-1] if text.endswith("\n") else text
    return body.split("\n") if body else []


def _event_types(strategy: str) -> list[type]:
    return [int, int, str, str, int, int, int, str] + [int] * (mx.EVENT_ARITY[strategy] - 8)


def _parse(lines: Sequence[str], types: list[type], what: str) -> list[tuple[Any, ...]]:
    rows: list[tuple[Any, ...]] = []
    for line in lines:
        cells = line.split(",")
        if len(cells) != len(types):
            raise mx.LogError(f"{what}: row with {len(cells)} columns, expected {len(types)}: {line}")
        rows.append(tuple(t(c) for t, c in zip(types, cells, strict=True)))
    return rows


def load_run_checked(meta: Mapping[str, Any], event_lines: Sequence[str], cost_lines: Sequence[str],
                     day_end_ms: Sequence[int] | NDArray[np.int64], day_end_bid: Sequence[int] | NDArray[np.int64],
                     day_end_ask: Sequence[int] | NDArray[np.int64], trade_from_ms: int | None,
                     lot_step: float = 0.01) -> mx.LoadedRun:
    """``metrics.load_run(check_cost_model=True)`` on rows that are already read (and hash-checked), empty logs allowed."""
    strategy, symbol = str(meta["strategy"]), str(meta["symbol"])
    size = mx.CONTRACT_SIZE[symbol]
    events = _parse(event_lines, _event_types(strategy), "events")
    cost_rows = _parse(cost_lines, [int, int, int, int, float, float], "costs")
    digits, start = int(meta["digits"]), float(meta["start_balance"])
    trades = mx.trades_from_log(strategy, events, cost_rows, digits, size, lot_step)
    sc = cost_model.scenario(str(meta["cost"]), str(meta["swap"]), symbol, bool(meta.get("gold_heavy", False)))
    times, weights = cost_model.rollovers(int(meta["first_ms"]), int(meta["last_ms"]))
    rec = mx.reconcile(trades, cost_model.Costs(sc, times, weights), lot_step)
    ends = [int(x) for x in day_end_ms]
    keep = [k for k, d in enumerate(ends) if trade_from_ms is None or d >= trade_from_ms]
    ends_k = [ends[k] for k in keep]
    bids_k = [int(day_end_bid[k]) for k in keep]
    asks_k = [int(day_end_ask[k]) for k in keep]
    eq = mx.daily_equity(trades, start, ends_k, bids_k, asks_k, size * lot_step / 10**digits)
    return mx.LoadedRun(meta=dict(meta), trades=trades, reconciliation=rec, balance=mx.balance_curve(trades, start),
                        day_end_ms=ends_k, daily_equity=eq, metrics=mx.metrics(trades, eq, start))


def largest_loss_fraction(net_usd: Sequence[float], start_balance: float) -> float | None:
    """Largest single-trade loss as a fraction of the balance before that trade (0.0 without a loss).

    ``None`` when the balance before some losing trade is not positive (the fraction is undefined).
    """
    balance, worst = start_balance, 0.0
    for x in net_usd:
        if x < 0:
            if balance <= 0:
                return None
            worst = max(worst, -x / balance)
        balance += x
    return worst


def daily_returns(equity: Sequence[float], start_balance: float) -> list[float]:
    """Simple daily equity returns ``E_k / E_(k-1) - 1`` with ``E_0 = start_balance`` (0.0 after a non-positive equity)."""
    out: list[float] = []
    prev = start_balance
    for e in equity:
        out.append(e / prev - 1.0 if prev > 0 else 0.0)
        prev = e
    return out


def load_job(ctx: _Context, json_path: Path) -> JobResult:
    """Read and check ONE result file; every failure is collected in ``failures`` (nothing is raised)."""
    name = json_path.stem
    try:
        meta = json.loads(json_path.read_text(encoding="utf-8"))
        if not isinstance(meta, dict):
            raise ValueError("not a JSON object")
        trial = str(meta["trial"])
        view = View(str(meta["engine"]), str(meta["cost"]), str(meta["swap"]), str(meta["policy"]), bool(meta["gold_heavy"]))
        symbol = str(meta["symbol"])
    except (OSError, ValueError, KeyError) as exc:
        return JobResult(name, None, None, [f"unreadable result file: {type(exc).__name__}: {exc}"])
    job = JobResult(name, trial, view, [])
    fails = job.failures
    job.files["json"] = file_sha256(json_path)
    if name != job_name(trial, view):
        fails.append(f"the file name does not match its content (expected {job_name(trial, view)})")
    by_id = {t["id"]: t for t in ctx.registry.trials}
    reg = by_id.get(trial)
    if reg is None:
        fails.append("trial is not in the registry")
    else:
        if reg["instrument"] != symbol:
            fails.append(f"symbol {symbol} differs from the registered instrument {reg['instrument']}")
        if STRATEGY_MODULE.get(reg["strategy"]) != meta.get("strategy"):
            fails.append(f"strategy {meta.get('strategy')} differs from the registered {reg['strategy']}")
    state_path = ctx.root / "_runner" / "state" / f"{name}.json"
    try:
        status = json.loads(state_path.read_text(encoding="utf-8")).get("status")
    except (OSError, ValueError, AttributeError):
        status = None
        fails.append("no readable runner state file")
    if status is not None and status != "done":
        fails.append(f"runner state is {status!r}, not 'done'")
    if meta.get("error"):
        fails.append(f"the run failed: {meta['error']}")
    if meta.get("mode") != "full":
        fails.append(f"mode is {meta.get('mode')!r}, not 'full'")
    if meta.get("window") != ctx.params.expect_window:
        fails.append(f"window is {meta.get('window')!r}, expected {ctx.params.expect_window!r}")
    if meta.get("start_balance") != ctx.params.start_balance:
        fails.append(f"start balance is {meta.get('start_balance')}, expected {ctx.params.start_balance}")
    if meta.get("registry_sha256") != ctx.registry.sha256:
        fails.append("registry_sha256 differs from the registry file given")
    if meta.get("log_files") is None:
        if not meta.get("error"):
            fails.append("no log_files (not a full-mode result)")
        return job
    lines: dict[str, list[str]] = {}
    for tag in ("events", "bars", "costs"):
        entry = meta["log_files"].get(tag) or {}
        path = json_path.parent / str(entry.get("file", f"missing-{tag}"))
        try:
            lines[tag] = _read_lines(path)
            job.files[tag] = file_sha256(path)
        except (OSError, EOFError, UnicodeDecodeError) as exc:
            fails.append(f"{tag} log unreadable: {type(exc).__name__}: {exc}")
            continue
        if len(lines[tag]) != entry.get("rows"):
            fails.append(f"{tag} log has {len(lines[tag])} rows, the result file says {entry.get('rows')}")
        if hashlib.sha256("\n".join(lines[tag]).encode()).hexdigest() != entry.get("sha256_of_rows"):
            fails.append(f"{tag} log rows do not match the sha256 in the result file")
    if len(lines) == 3:
        combined = hashlib.sha256("\n".join([*lines["events"], "#", *lines["bars"], "#", *lines["costs"]]).encode()).hexdigest()
        job.log_sha256 = combined
        if combined != meta.get("log_sha256"):
            fails.append("the combined log_sha256 of the three log files differs from the result file")
    sc_mult = cost_model.scenario(view.cost, view.swap, symbol, view.gold_heavy).spread_mult
    de = ctx.get_dayends(symbol, sc_mult)
    if de is None:
        fails.append(f"no day-end cache {symbol}_{mult_tag(sc_mult)}.npz")
    else:
        months = meta.get("months") or ["", ""]
        if de.first_month > ctx.trade_from_month or de.last_month != months[1]:
            fails.append(f"day-end cache covers {de.first_month}..{de.last_month}, the run trades {ctx.trade_from_month}..{months[1]}")
        job.files["dayends"] = de.sha256
    if len(lines) != 3 or de is None or len(fails) > 0:
        return job
    try:
        run = load_run_checked(meta, lines["events"], lines["costs"], de.ts, de.bid, de.ask, ctx.trade_from_ms)
    except Exception as exc:
        fails.append(f"{type(exc).__name__}: {exc}")
        return job
    rec = run.reconciliation
    job.metrics = run.metrics
    job.reconciliation = {"ok": rec.ok, "n_trades": rec.n_trades, "max_abs_residual": rec.max_abs_residual,
                          "max_model_residual": rec.max_model_residual, "model_mismatches": rec.model_mismatches}
    if not rec.ok:
        fails.append(f"reconciliation failed: residual {rec.max_abs_residual:.3g}, model residual {rec.max_model_residual}, "
                     f"{rec.model_mismatches} model mismatches")
    nets = [t.net_usd for t in run.trades]
    job.max_loss_fraction = largest_loss_fraction(nets, float(meta["start_balance"]))
    if view == ctx.accept:
        job.net_usd = np.asarray(nets, dtype=np.float64)
        ends = np.asarray(de.ts)
        keep = ends >= ctx.trade_from_ms
        job.day_keys = [int(d) for d in de.day[keep]]
        job.daily_returns = daily_returns(run.daily_equity, float(meta["start_balance"]))
        if len(job.day_keys) != len(job.daily_returns):
            fails.append("internal: day keys and daily equity differ in length")
    return job


# ---------------------------------------------------------------------------------------------------------------------
# bootstrap pieces (G5, G8)


def _chunk(n: int) -> int:
    return max(1, _CHUNK_CELLS // max(n, 1))


def bootstrap_expectancy_ci(net_usd: Sequence[float] | NDArray[np.float64], block: int, n_boot: int, rng: np.random.Generator) -> dict[str, Any]:
    """95% percentile interval of the mean net USD per trade, stationary bootstrap with mean block ``block``.

    Lower end = ``method="lower"`` order statistic at 2.5%, upper end = ``method="higher"`` at 97.5% (as
    ``selection_stats.bootstrap_ci``; no interpolation). Indices come from ``selection_stats.stationary_bootstrap_indices``.
    """
    x = np.asarray(net_usd, dtype=np.float64)
    n = len(x)
    means = np.empty(n_boot, dtype=np.float64)
    step = _chunk(n)
    for s in range(0, n_boot, step):
        size = min(step, n_boot - s)
        idx = ss.stationary_bootstrap_indices(n, float(block), size, rng)
        means[s:s + size] = x[idx].mean(axis=1)
    alpha = 1.0 - CI_LEVEL
    return {"point": float(x.mean()), "lower": float(np.quantile(means, alpha / 2.0, method="lower")),
            "upper": float(np.quantile(means, 1.0 - alpha / 2.0, method="higher")), "level": CI_LEVEL, "n_boot": n_boot,
            "block": block, "n_obs": n}


def monte_carlo_drawdown(net_usd: Sequence[float] | NDArray[np.float64], start_balance: float, block: int, n_boot: int,
                         rng: np.random.Generator) -> dict[str, Any]:
    """Block-bootstrap the per-trade return fractions ``net / balance before`` and measure the drawdown of each path.

    Each path is the compounded product of ``1 + r`` (floored at 0: a path that reaches zero stays ruined) of the
    resampled fractions; its drawdown is the maximum over time of ``(peak - value) / peak`` with the start value 1.0 as a
    peak. ``dd95`` = 95th percentile (``method="higher"``), ``p_ruin`` = share of paths with drawdown >= 50%.
    Returns ``{"computable": False, ...}`` when some balance before a trade is not positive.
    """
    x = np.asarray(net_usd, dtype=np.float64)
    n = len(x)
    before = start_balance + np.concatenate(([0.0], np.cumsum(x)[:-1]))
    if bool((before <= 0).any()):
        return {"computable": False, "reason": "the balance before some trade is not positive"}
    frac = x / before
    dd = np.empty(n_boot, dtype=np.float64)
    step = _chunk(n + 1)
    for s in range(0, n_boot, step):
        size = min(step, n_boot - s)
        idx = ss.stationary_bootstrap_indices(n, float(block), size, rng)
        path = np.cumprod(np.maximum(1.0 + frac[idx], 0.0), axis=1)
        full = np.concatenate([np.ones((size, 1)), path], axis=1)
        peak = np.maximum.accumulate(full, axis=1)
        dd[s:s + size] = ((peak - full) / peak).max(axis=1)
    return {"computable": True, "dd95": float(np.quantile(dd, 0.95, method="higher")), "dd_mean": float(dd.mean()),
            "dd_max": float(np.max(dd)), "p_ruin": float(np.mean(dd >= MC_DD_RUIN)), "n_boot": n_boot, "block": block, "n_obs": n}


# ---------------------------------------------------------------------------------------------------------------------
# per-trial gates


def _gate(gate: str, value: Any, threshold: Any, passed: bool, note: str = "") -> dict[str, Any]:
    return {"id": gate, "name": GATE_NAMES[gate], "value": value, "threshold": threshold, "passed": bool(passed), "note": note}


def profit_factor_of(m: Mapping[str, Any]) -> float | None:
    """PF of a metrics dict; ``+inf`` for wins without a loss; ``None`` when there is no win and no loss."""
    pf = m.get("profit_factor")
    if pf is not None:
        return float(pf)
    return math.inf if m.get("profit_factor_no_loss") else None


def g7_member(job: JobResult | None) -> dict[str, Any]:
    """A family member's numbers for G7. Unusable or trade-less members count as PF 0.0 and not positive."""
    if job is None or not job.usable or job.metrics is None:
        return {"pf": 0.0, "expectancy": None, "positive": False, "used": False}
    pf = profit_factor_of(job.metrics)
    exp = job.metrics["expectancy_usd"]
    return {"pf": 0.0 if pf is None else pf, "expectancy": exp, "positive": exp is not None and exp > 0, "used": True}


def _median(values: Sequence[float]) -> float:
    s = sorted(values)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def gate_g7(trial: str, members: Mapping[str, JobResult | None]) -> dict[str, Any]:
    stats = {tid: g7_member(job) for tid, job in members.items()}
    pfs = [s["pf"] for s in stats.values()]
    median_pf = _median(pfs)
    positive = sum(1 for s in stats.values() if s["positive"])
    n = len(stats)
    passed = median_pf >= G7_MIN_MEDIAN_PF and 2 * positive >= n
    unused = sorted(t for t, s in stats.items() if not s["used"])
    note = f"{n} members, {positive} with expectancy > 0"
    if unused:
        note += f"; counted as PF 0 and not positive (no usable acceptance result): {unused}"
    value = {"median_pf": median_pf, "n_members": n, "n_positive_expectancy": positive,
             "members": {t: {"pf": s["pf"], "expectancy": s["expectancy"], "used": s["used"]} for t, s in sorted(stats.items())}}
    return _gate("G7", value, {"median_pf": G7_MIN_MEDIAN_PF, "positive_share": 0.5}, passed, note)


def _policy_metrics(job: JobResult | None) -> rg.PolicyMetrics | None:
    if job is None or not job.usable or job.metrics is None:
        return None
    pf, exp = profit_factor_of(job.metrics), job.metrics["expectancy_usd"]
    if pf is None or exp is None:
        return None
    return rg.PolicyMetrics(expectancy=float(exp), profit_factor=float(pf))


def gate_g6(p0: JobResult | None, p2: JobResult | None, p3: JobResult | None) -> dict[str, Any]:
    rg.require_causal("P0", "G6 headline")
    rg.require_causal("P2", "G6 headline")
    m0, m2, m3 = _policy_metrics(p0), _policy_metrics(p2), _policy_metrics(p3)
    thr = {"pf_difference": rg.PF_TOLERANCE, "p3": "veto only"}
    if m0 is None or m2 is None:
        return _gate("G6", None, thr, False, "P0 or P2 result is missing, unusable or has no trades")
    inputs = {"P0": m0, "P2": m2}
    if m3 is not None:
        inputs["P3"] = m3
    sens = rg.data_sensitivity(inputs)
    value = {"p0": {"expectancy": m0.expectancy, "pf": m0.profit_factor}, "p2": {"expectancy": m2.expectancy, "pf": m2.profit_factor},
             "p3": None if m3 is None else {"expectancy": m3.expectancy, "pf": m3.profit_factor},
             "pf_difference_p0_p2": abs(m0.profit_factor - m2.profit_factor), "stable_p0_p2": sens.stable_p0_p2, "p3_veto": sens.p3_veto}
    note = "; ".join(sens.reasons)
    if m3 is None:
        note = (note + "; " if note else "") + "P3 not available: no veto applied"
    return _gate("G6", value, thr, not sens.data_sensitive, note)


@dataclass(frozen=True)
class TrialViews:
    """The jobs of one trial that the gates read (``None`` = not present)."""

    acceptance: JobResult | None
    ss06b: JobResult | None
    p2: JobResult | None
    p3: JobResult | None


def evaluate_trial_gates(trial_id: str, views: TrialViews, family: Mapping[str, JobResult | None], params: Params,
                         missing: Sequence[str] = ()) -> dict[str, Any]:
    """All nine gates of one trial. ``missing`` = names of required jobs that do not exist (a G0 failure)."""
    g0_fail = [f"missing job {m}" for m in missing]
    for job in (views.acceptance, views.ss06b, views.p2, views.p3):
        if job is not None:
            g0_fail += [f"{job.name}: {f}" for f in job.failures]
    gates: dict[str, dict[str, Any]] = {"G0": _gate("G0", g0_fail, "no failure in any job the gates use", not g0_fail,
                                                    f"{len(g0_fail)} failure(s)")}
    acc = views.acceptance
    ok = acc is not None and acc.usable and acc.metrics is not None
    m: Mapping[str, Any] = acc.metrics if acc is not None and acc.metrics is not None else {}
    why = "no usable acceptance result"
    # G1
    n = int(m["n_trades"]) if ok else None
    gates["G1"] = _gate("G1", n, MIN_TRADES, ok and n is not None and n >= MIN_TRADES, "" if ok else why)
    # G2
    pf = profit_factor_of(m) if ok else None
    if not ok:
        gates["G2"] = _gate("G2", None, MIN_PF, False, why)
    elif pf is None:
        gates["G2"] = _gate("G2", None, MIN_PF, False, "PF undefined: no win and no loss")
    elif math.isinf(pf):
        enough = (n or 0) >= MIN_TRADES
        gates["G2"] = _gate("G2", None, MIN_PF, enough, "PF undefined (no loss): taken as +inf" if enough else "PF undefined (no loss) and G1 not passed")
    else:
        gates["G2"] = _gate("G2", pf, MIN_PF, pf >= MIN_PF)
    # G3
    b = views.ss06b.metrics if views.ss06b is not None and views.ss06b.usable else None
    exp_b = None if b is None else b["expectancy_usd"]
    gates["G3"] = _gate("G3", exp_b, "> 0", exp_b is not None and exp_b > 0, "" if b is not None else "no usable P0 x SS06B x SWAPCUR result")
    # G4
    dd = m.get("max_equity_dd_pct") if ok else None
    gates["G4"] = _gate("G4", dd, MAX_EQUITY_DD_PCT, dd is not None and dd <= MAX_EQUITY_DD_PCT,
                        "" if ok else why)
    # G5 and G8 share the block length
    g5: dict[str, Any] | None = None
    g8: dict[str, Any] | None = None
    block: int | None = None
    if ok and acc is not None and acc.net_usd is not None and len(acc.net_usd) >= MIN_BOOT_OBS:
        net = acc.net_usd
        block = ss.block_length(net, minimum=MIN_BLOCK)
        g5 = bootstrap_expectancy_ci(net, block, params.n_boot, np.random.default_rng(derive_seed(params.seed_salt, trial_id, "G5")))
        g8 = monte_carlo_drawdown(net, params.start_balance, block, params.n_boot,
                                  np.random.default_rng(derive_seed(params.seed_salt, trial_id, "G8")))
    short = f"needs at least {MIN_BOOT_OBS} trades" if ok else why
    if g5 is None:
        gates["G5"] = _gate("G5", None, "lower bound > 0", False, short)
    else:
        gates["G5"] = _gate("G5", g5, "lower bound > 0", g5["lower"] > 0, f"block {block}")
    # G6
    gates["G6"] = gate_g6(acc if ok else None, views.p2, views.p3)
    # G7
    gates["G7"] = gate_g7(trial_id, family)
    # G8
    thr8 = {"dd95_max": MC_MAX_DD95, "p_ruin_below": MC_MAX_P_RUIN}
    if g8 is None:
        gates["G8"] = _gate("G8", None, thr8, False, short)
    elif not g8["computable"]:
        gates["G8"] = _gate("G8", None, thr8, False, g8["reason"])
    else:
        gates["G8"] = _gate("G8", g8, thr8, g8["dd95"] <= MC_MAX_DD95 and g8["p_ruin"] < MC_MAX_P_RUIN, f"block {block}")
    first = next((g for g in GATES if not gates[g]["passed"]), None)
    return {"gates": gates, "first_failed": first, "all_gates_passed": first is None}


def label_of(first_failed: str | None, candidate_label: str) -> str:
    """Label of a trial: the first failed gate names it, otherwise ``candidate_label`` (wave level decides)."""
    return GATE_LABEL[first_failed] if first_failed is not None else candidate_label


# ---------------------------------------------------------------------------------------------------------------------
# wave level


def daily_matrix(trial_ids: Sequence[str], series: Mapping[str, tuple[Sequence[int], Sequence[float]]]) -> tuple[list[int], NDArray[np.float64]]:
    """(day keys, matrix) with one column per trial id (in the order given): the union of the days of all trials, 0.0 for a
    day a trial has no value for; a trial without ``series`` (or an empty one) is an all-zero column."""
    days = sorted({d for t in trial_ids for d in series.get(t, ((), ()))[0]})
    pos = {d: i for i, d in enumerate(days)}
    mat = np.zeros((len(days), len(trial_ids)), dtype=np.float64)
    for j, t in enumerate(trial_ids):
        keys, vals = series.get(t, ((), ()))
        for d, v in zip(keys, vals, strict=True):
            mat[pos[d], j] = v
    return days, mat


def wave_controls(matrix: NDArray[np.float64], trial_ids: Sequence[str], n_trials: int, n_boot: int, salt: str) -> dict[str, Any]:
    """SPA, PBO, the Sharpe distribution and the DSR of every column. A control that cannot be computed is reported with
    ``computed False``, its reason, and ``pass False`` (nothing is raised)."""
    out: dict[str, Any] = {"rows": int(matrix.shape[0]), "columns": int(matrix.shape[1]), "n_trials_dsr": n_trials}
    try:
        block = ss.spa_block_length(matrix)
        res = ss.spa_test(matrix, float(block), n_boot, np.random.default_rng(derive_seed(salt, "WAVE", "SPA")))
        dec = ss.spa_decision(res, SPA_ALPHA)
        best = trial_ids[int(res.best_index)]
        out["spa"] = {"computed": True, "pass": bool(dec["pass"]), "alpha": SPA_ALPHA, "block": block, "n_boot": n_boot,
                      "p_lower": res.p_spa_lower, "p_consistent": res.p_spa_consistent, "p_upper": res.p_spa_upper,
                      "p_reality_check": res.p_rc, "best_trial": best, "best_trial_individual_p": float(res.p_individual[res.best_index]),
                      "t_spa": res.t_spa, "degenerate_columns": [trial_ids[int(i)] for i in np.flatnonzero(res.degenerate)]}
    except ValueError as exc:
        out["spa"] = {"computed": False, "pass": False, "reason": str(exc)}
    try:
        pbo = ss.pbo_cscv(matrix, PBO_BLOCKS, "sharpe")
        out["pbo"] = {"computed": True, "pass": bool(pbo.pbo < PBO_MAX), "threshold": PBO_MAX, "pbo": pbo.pbo, "n_splits": pbo.n_splits,
                      "n_blocks": pbo.n_blocks, "rows_per_block": pbo.rows_per_block, "rows_dropped": pbo.rows_dropped,
                      "metric": pbo.metric, "logit_summary": dict(pbo.logit_summary), "prob_loss": pbo.prob_loss,
                      "selection_counts": {t: int(c) for t, c in zip(trial_ids, pbo.selection_counts, strict=True)}}
    except ValueError as exc:
        out["pbo"] = {"computed": False, "pass": False, "reason": str(exc)}
    try:
        sharpe = ss.daily_sharpe(matrix)
        q = np.quantile(sharpe, [0.05, 0.25, 0.5, 0.75, 0.95])
        out["sharpe"] = {"computed": True, "per_trial_daily": {t: float(s) for t, s in zip(trial_ids, sharpe, strict=True)},
                         "annualisation": math.sqrt(mx.TRADING_DAYS),
                         "summary_daily": {"min": float(np.min(sharpe)), "q05": float(q[0]), "q25": float(q[1]), "median": float(q[2]),
                                           "q75": float(q[3]), "q95": float(q[4]), "max": float(np.max(sharpe)),
                                           "variance": float(np.var(sharpe, ddof=1)) if len(sharpe) > 1 else None}}
        dsr: dict[str, Any] = {}
        for j, t in enumerate(trial_ids):
            try:
                r = ss.deflated_sharpe_ratio(matrix[:, j], sharpe, n_trials)
                dsr[t] = {"computed": True, "dsr": r.dsr, "pass": bool(r.dsr > DSR_MIN), "sr_daily": r.sr_daily, "sr0_daily": r.sr0_daily,
                          "psr_vs_zero": r.psr_vs_zero, "skew": r.skew, "kurt": r.kurt}
            except ValueError as exc:
                dsr[t] = {"computed": False, "dsr": None, "pass": False, "reason": str(exc)}
        out["dsr"] = dsr
    except ValueError as exc:
        out["sharpe"] = {"computed": False, "reason": str(exc)}
        out["dsr"] = {t: {"computed": False, "dsr": None, "pass": False, "reason": str(exc)} for t in trial_ids}
    return out


def finalists(candidates: Sequence[str], wave: Mapping[str, Any]) -> list[str]:
    """Candidates (passed G0..G8) that also pass SPA, PBO and their own DSR. Empty when SPA or PBO fails."""
    if not wave["spa"]["pass"] or not wave["pbo"]["pass"]:
        return []
    return [t for t in candidates if wave["dsr"][t]["pass"]]


# ---------------------------------------------------------------------------------------------------------------------
# the whole evaluation


def default_code_files() -> dict[str, Path]:
    pkg = Path(__file__).resolve().parent
    files = {f"vektorix/backtest/{p.name}": p for p in (pkg / "metrics.py", pkg / "selection_stats.py", pkg / "report_guard.py",
                                                       pkg / "costs.py", pkg / "evaluation.py")}
    script = pkg.parents[1] / "scripts" / "is_evaluate.py"
    if script.exists():
        files["scripts/is_evaluate.py"] = script
    return files


def _summary(job: JobResult | None) -> dict[str, Any] | None:
    if job is None or job.metrics is None:
        return None
    m = job.metrics
    keys = ("n_trades", "profit_factor", "profit_factor_no_loss", "expectancy_usd", "expectancy_r", "win_rate", "sharpe", "sortino",
            "sortino_neg_std", "max_equity_dd_pct", "max_balance_dd_pct", "recovery_factor", "net_profit_usd")
    out = {k: m[k] for k in keys}
    out["max_single_loss_fraction"] = job.max_loss_fraction
    return out


@dataclass
class ResultSet:
    """Everything read from one result folder: every job (with its failures) and the jobs of each trial."""

    registry: Registry
    params: Params
    views: dict[str, View]
    trade_from: str
    jobs: dict[str, JobResult]
    by_trial: dict[str, dict[View, JobResult]]
    stray: list[str]
    missing: dict[str, list[str]]  # trial id -> names of required jobs without a result file

    @property
    def accept(self) -> View:
        return self.views["acceptance"]

    def trial_views(self, trial_id: str) -> TrialViews:
        tv = self.by_trial[trial_id]
        return TrialViews(tv.get(self.views["acceptance"]), tv.get(self.views["ss06b"]), tv.get(self.views["p2"]), tv.get(self.views["p3"]))


def load_result_set(root: Path, registry_path: Path, params: Params | None = None) -> ResultSet:
    """Read every result file of ``root/res``. Raises ``IncompleteResultSet`` when a required job file is missing and
    ``params.allow_incomplete`` is False (checked before any file is parsed)."""
    params = params or Params()
    reg = load_registry(registry_path)
    lo, _hi = window_bounds(reg.windows, params.expect_window)
    trade_from = params.trade_from or lo
    views = required_views(params.engine)
    accept = views["acceptance"]
    res_dir = root / "res"
    missing: dict[str, list[str]] = {t: [] for t in reg.ids()}
    for t in reg.ids():
        for v in views.values():
            if not (res_dir / f"{job_name(t, v)}.json").exists():
                missing[t].append(job_name(t, v))
    all_missing = sorted(n for names in missing.values() for n in names)
    if all_missing and not params.allow_incomplete:
        raise IncompleteResultSet(all_missing)
    ctx = _Context(root, reg, params, month_start_ms(trade_from), trade_from, accept)
    jobs: dict[str, JobResult] = {}
    by_trial: dict[str, dict[View, JobResult]] = {t: {} for t in reg.ids()}
    stray: list[str] = []
    paths = sorted(res_dir.glob("*.json")) if res_dir.is_dir() else []
    for path in paths:
        job = load_job(ctx, path)
        jobs[job.name] = job
        if job.trial in by_trial and job.view is not None and job.name == job_name(job.trial, job.view):
            by_trial[job.trial][job.view] = job
        else:
            stray.append(job.name)
    return ResultSet(reg, params, views, trade_from, jobs, by_trial, sorted(stray), missing)


def build_wave_matrix(rs: ResultSet) -> tuple[list[int], list[str], NDArray[np.float64], list[str]]:
    """(day keys, trial ids, matrix, ids whose column is substituted by zeros). One column per registered trial, sorted by
    id; the daily equity returns of the acceptance view; a trial without a usable acceptance result is an all-zero column
    (and is listed in the last element); a usable trial without trades is an all-zero column too."""
    ids = rs.registry.ids()
    series: dict[str, tuple[Sequence[int], Sequence[float]]] = {}
    substituted: list[str] = []
    for tid in ids:
        acc = rs.trial_views(tid).acceptance
        if acc is not None and acc.usable:
            series[tid] = (acc.day_keys, acc.daily_returns)
        else:
            substituted.append(tid)
    days, matrix = daily_matrix(ids, series)
    return days, ids, matrix, substituted


def evaluate(root: Path, registry_path: Path, params: Params | None = None,
             code_files: Mapping[str, Path] | None = None) -> dict[str, Any]:
    """Load ``root`` and evaluate it (see ``load_result_set`` and ``evaluate_set``)."""
    return evaluate_set(load_result_set(root, registry_path, params), code_files)


def evaluate_set(rs: ResultSet, code_files: Mapping[str, Path] | None = None) -> dict[str, Any]:
    """Gates of every trial, the wave controls, the labels and the whole report data as a JSON-safe dict."""
    params, reg, accept = rs.params, rs.registry, rs.accept
    ids = reg.ids()
    all_missing = sorted(n for names in rs.missing.values() for n in names)
    families = reg.families()
    trials_out: dict[str, Any] = {}
    for tr in reg.trials:
        tid = tr["id"]
        tview = rs.trial_views(tid)
        family = {m: rs.by_trial[m].get(accept) for m in families[(tr["strategy"], tr["instrument"])]}
        gates = evaluate_trial_gates(tid, tview, family, params, rs.missing[tid])
        acc = tview.acceptance
        parity = "NOT_RUN"
        nautilus = rs.by_trial[tid].get(replace(accept, engine="nautilus")) if accept.engine == "reference" else None
        if nautilus is not None:
            if acc is None or acc.log_sha256 is None or nautilus.log_sha256 is None:
                parity = "UNKNOWN"
            else:
                parity = "MATCH" if acc.log_sha256 == nautilus.log_sha256 else "MISMATCH"
        trials_out[tid] = {"strategy": tr["strategy"], "instrument": tr["instrument"], "family": [tr["strategy"], tr["instrument"]],
                           "summary": _summary(acc if acc is not None and acc.usable else None), "engine_parity": parity,
                           "jobs": {k: (None if j is None else j.name) for k, j in
                                    zip(("acceptance", "ss06b", "p2", "p3"), (tview.acceptance, tview.ss06b, tview.p2, tview.p3), strict=True)},
                           **gates}

    days, _ids, matrix, substituted = build_wave_matrix(rs)
    n_trials = params.n_trials or len(ids)
    wave: dict[str, Any] = wave_controls(matrix, ids, n_trials, params.n_boot, params.seed_salt)
    zero_cols = [t for j, t in enumerate(ids) if t not in substituted and not matrix[:, j].any()]
    wave["matrix"] = {"first_day": days[0] if days else None, "last_day": days[-1] if days else None,
                      "substituted_zero_columns": sorted(substituted), "all_zero_columns": zero_cols,
                      "note": "columns of trials without a usable acceptance result are all zero"}
    candidates = [t for t in ids if trials_out[t]["all_gates_passed"]]
    final = finalists(candidates, wave)
    for tid in ids:
        entry = trials_out[tid]
        entry["candidate"] = tid in candidates
        entry["finalist"] = tid in final
        reasons: list[str] = []
        if tid in candidates and tid not in final:
            if not wave["spa"]["pass"]:
                reasons.append("SPA")
            if not wave["pbo"]["pass"]:
                reasons.append("PBO")
            if not wave["dsr"][tid]["pass"]:
                reasons.append("DSR")
        entry["wave_failures"] = reasons
        entry["label"] = label_of(entry["first_failed"], "FINALIST" if tid in final else "NOT PROVEN")
        entry["label_class"] = LABEL_CLASS.get(entry["label"], entry["label"])
    wave["finalists"] = final
    wave["candidates"] = candidates

    code = {k: file_sha256(p) for k, p in sorted((code_files or default_code_files()).items())}
    jobs_out: dict[str, Any] = {}
    for name in sorted(rs.jobs):
        j = rs.jobs[name]
        jobs_out[name] = {"trial": j.trial, "view": None if j.view is None else {"engine": j.view.engine, "cost": j.view.cost, "swap": j.view.swap,
                                                                                    "policy": j.view.policy, "gold_heavy": j.view.gold_heavy},
                          "usable": j.usable, "failures": j.failures, "metrics": j.metrics, "reconciliation": j.reconciliation,
                          "max_single_loss_fraction": j.max_loss_fraction, "log_sha256": j.log_sha256, "files_sha256": j.files}
    result: dict[str, Any] = _sanitize({
        "schema": SCHEMA,
        "incomplete": bool(all_missing),
        "missing_required_jobs": all_missing,
        "parameters": {"n_boot": params.n_boot, "seed_salt": params.seed_salt, "expect_window": params.expect_window, "engine": params.engine,
                       "start_balance": params.start_balance, "trade_from": rs.trade_from, "n_trials_dsr": n_trials,
                       "allow_incomplete": params.allow_incomplete,
                       "required_views": {k: v.label() for k, v in rs.views.items()}},
        "thresholds": {"G1_min_trades": MIN_TRADES, "G2_min_pf": MIN_PF, "G4_max_equity_dd_pct": MAX_EQUITY_DD_PCT, "G5_level": CI_LEVEL,
                       "G6_pf_tolerance": rg.PF_TOLERANCE, "G7_min_median_pf": G7_MIN_MEDIAN_PF, "G8_dd95_max": MC_MAX_DD95,
                       "G8_p_ruin_below": MC_MAX_P_RUIN, "spa_alpha": SPA_ALPHA, "pbo_max": PBO_MAX, "dsr_min": DSR_MIN},
        "registry_sha256": reg.sha256,
        "code_sha256": code,
        "trial_ids": ids,
        "trials": trials_out,
        "wave": wave,
        "jobs": jobs_out,
        "stray_result_files": rs.stray,
    })
    return result


# ---------------------------------------------------------------------------------------------------------------------
# serialisation


def _sanitize(obj: Any) -> Any:
    """JSON-safe copy: numpy scalars to Python, tuples to lists, +-inf to the strings "+inf" / "-inf", NaN to None."""
    if isinstance(obj, Mapping):
        return {str(k): _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [_sanitize(v) for v in obj.tolist()]
    if isinstance(obj, np.generic):
        obj = obj.item()
    if isinstance(obj, float):
        if math.isnan(obj):
            return None
        if math.isinf(obj):
            return "+inf" if obj > 0 else "-inf"
    return obj


def canonical_json(ev: Mapping[str, Any]) -> str:
    """Byte-stable text of an evaluation: sorted keys, one-space indent, no NaN, trailing newline."""
    return json.dumps(ev, sort_keys=True, indent=1, allow_nan=False, ensure_ascii=True) + "\n"


# ---------------------------------------------------------------------------------------------------------------------
# markdown (tables of protocol section 5; headings in Uzbek Latin)


def _n(x: Any, nd: int = 2) -> str:
    if x is None:
        return "-"
    if isinstance(x, str):
        return x.replace("+inf", "inf")
    return f"{x:.{nd}f}"


def _pct(x: Any, nd: int = 2) -> str:
    return "-" if x is None else f"{x * 100:.{nd}f}%"


def _row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    return [_row(head), _row(["---"] * len(head)), *(_row(r) for r in rows), ""]


def _job_cells(jobs: Mapping[str, Any], name: str | None) -> list[str]:
    j = jobs.get(name) if name else None
    if j is None or j["metrics"] is None:
        return ["-"] * 6
    m = j["metrics"]
    flag = "" if j["usable"] else " (G0!)"
    return [str(m["n_trades"]) + flag, _n(m["profit_factor"]), _n(m["expectancy_usd"]), _n(m["sharpe"]), _n(m["max_equity_dd_pct"]),
            _pct(j["max_single_loss_fraction"])]


def render_markdown(ev: Mapping[str, Any]) -> str:
    """The report tables as Markdown. FACT / INFERENCE labels are added later by a human."""
    trials, jobs, wave = ev["trials"], ev["jobs"], ev["wave"]
    ids: list[str] = ev["trial_ids"]
    out: list[str] = []
    if ev["incomplete"]:
        out.append(f"INCOMPLETE: {len(ev['missing_required_jobs'])} jobs required for the acceptance view are missing; "
                   "the numbers below are not an acceptance result.")
        out.append("")
    out += ["# IS to'lqini baholash hisoboti", "",
            f"Sxema: `{ev['schema']}` · reyestr SHA-256: `{ev['registry_sha256']}`", ""]
    out += ["## 1. Qabul ko'rinishi (reference x SS06A x SWAPCUR x P0)", ""]
    head = ["trial", "savdolar", "PF", "exp USD", "exp R", "win rate", "Sharpe", "Sortino", "equity DD %", "balans DD %", "recovery",
            *GATES, "belgi"]
    rows = []
    for t in ids:
        e = trials[t]
        s = e["summary"] or {}
        gcells = ["OK" if e["gates"][g]["passed"] else "FAIL" for g in GATES]
        rows.append([t, _n(s.get("n_trades"), 0), _n(s.get("profit_factor")), _n(s.get("expectancy_usd")), _n(s.get("expectancy_r"), 3),
                     _pct(s.get("win_rate"), 1), _n(s.get("sharpe")), _n(s.get("sortino")), _n(s.get("max_equity_dd_pct")),
                     _n(s.get("max_balance_dd_pct")), _n(s.get("recovery_factor")), *gcells, e["label"]])
    out += _table(head, rows)
    out += ["## 2. Darvoza qiymatlari", ""]
    rows = []
    for t in ids:
        g = trials[t]["gates"]
        g5, g6, g7, g8 = g["G5"]["value"], g["G6"]["value"], g["G7"]["value"], g["G8"]["value"]
        rows.append([t, _n(g["G1"]["value"], 0), _n(g["G2"]["value"]), _n(g["G3"]["value"]), _n(g["G4"]["value"]),
                     _n(g5["lower"]) if g5 else "-", _n(g6["pf_difference_p0_p2"]) if g6 else "-",
                     "veto" if g6 and g6["p3_veto"] else "-", _n(g7["median_pf"]) if g7 else "-",
                     _pct(g8["dd95"]) if g8 else "-", _pct(g8["p_ruin"]) if g8 else "-", str(trials[t]["engine_parity"])])
    out += _table(["trial", "G1 savdolar", "G2 PF", "G3 exp SS06B", "G4 DD %", "G5 quyi chegara", "G6 |dPF|", "G6 P3", "G7 PF mediana",
                   "G8 DD95", "G8 P(DD>=50%)", "dvigatel paritetsi"], rows)
    out += ["## 3. To'lqin darajasidagi nazoratlar", ""]
    spa, pbo, dsr = wave["spa"], wave["pbo"], wave["dsr"]
    out.append(f"Matritsa: {wave.get('rows')} kun x {wave.get('columns')} trial; nol ustunlar: {wave['matrix']['all_zero_columns']}; "
               f"almashtirilgan (natijasi ishlatilmagan) ustunlar: {wave['matrix']['substituted_zero_columns']}")
    out.append("")
    if spa["computed"]:
        out += _table(["SPA", "qiymat"], [["p lower", _n(spa["p_lower"], 4)], ["p consistent (qaror)", _n(spa["p_consistent"], 4)],
                                         ["p upper", _n(spa["p_upper"], 4)], ["Reality Check p", _n(spa["p_reality_check"], 4)],
                                         ["eng yaxshi trial", spa["best_trial"]], ["eng yaxshi trialning yakka p", _n(spa["best_trial_individual_p"], 4)],
                                         ["blok", str(spa["block"])], ["natija", "OK" if spa["pass"] else "FAIL"]])
    else:
        out += [f"SPA hisoblanmadi: {spa.get('reason')}", ""]
    if pbo["computed"]:
        ls = pbo["logit_summary"]
        out += _table(["PBO", "qiymat"], [["PBO", _n(pbo["pbo"], 4)], ["bo'linishlar", str(pbo["n_splits"])], ["P(OOS < 0)", _n(pbo["prob_loss"], 4)],
                                         *[[f"logit {k}", _n(ls[k], 3)] for k in ("min", "q05", "q25", "median", "q75", "q95", "max", "mean", "std")],
                                         ["natija", "OK" if pbo["pass"] else "FAIL"]])
    else:
        out += [f"PBO hisoblanmadi: {pbo.get('reason')}", ""]
    sh = wave.get("sharpe", {})
    if sh.get("computed"):
        out += ["### Kunlik Sharpe taqsimoti (kunlik, yillik emas)", ""]
        out += _table(["ko'rsatkich", "qiymat"], [[k, _n(v, 5)] for k, v in sh["summary_daily"].items()])
    rows = []
    for t in ids:
        d = dsr[t]
        e = trials[t]
        rows.append([t, _n(d.get("dsr"), 4), "OK" if d["pass"] else "FAIL", "ha" if e["candidate"] else "yo'q", "ha" if e["finalist"] else "yo'q",
                     ",".join(e["wave_failures"]) or "-"])
    out += _table(["trial", "DSR", "DSR > 0.95", "nomzod (G0-G8)", "finalist", "to'lqin rad etishi"], rows)
    out += [f"Finalistlar: {wave['finalists']}", ""]
    out += ["## 4. Xarajat ko'rinishlari (P0 siyosati)", ""]
    for cost in ("BASE", "SS06A", "SS06B"):
        for swap in ("SWAP0", "SWAPCUR", "SWAP2X"):
            rows = []
            for t in ids:
                name = f"{t}.{ev['parameters']['engine']}.{cost}.{swap}"
                rows.append([t, *_job_cells(jobs, name if name in jobs else None)])
            if any(r[1] != "-" for r in rows):
                out += [f"### {cost} x {swap}", ""]
                out += _table(["trial", "savdolar", "PF", "exp USD", "Sharpe", "equity DD %", "eng katta zarar / balans"], rows)
    out += ["## 5. Siyosatlar (SS06A x SWAPCUR)", ""]
    rows = []
    for t in ids:
        j = trials[t]["jobs"]
        rows.append([t, *[c for key in ("acceptance", "p2", "p3") for c in _job_cells(jobs, j[key])[:4]]])
    out += _table(["trial", "P0 n", "P0 PF", "P0 exp", "P0 Sharpe", "P2 n", "P2 PF", "P2 exp", "P2 Sharpe", "P3 n", "P3 PF", "P3 exp",
                   "P3 Sharpe"], rows)
    heavy = [(n, j) for n, j in sorted(jobs.items()) if j["view"] and j["view"]["gold_heavy"]]
    if heavy:
        out += ["## 6. Oltin og'ir slippage (SS06A x SWAPCUR)", ""]
        out += _table(["ish", "savdolar", "PF", "exp USD", "Sharpe", "equity DD %", "eng katta zarar / balans"],
                      [[n, *_job_cells(jobs, n)] for n, _ in heavy])
    out += ["## 7. Cheklovlar", "",
            "- Tick manbasi `unverified_source`.",
            "- Maksimal equity pasayishi kun oxiri (NY 17:00) namunalari bo'yicha: kun ichidagi cho'qqilar ko'rinmaydi, haqiqiy pasayishning quyi chegarasi.",
            "- Stop out modellanmagan (SS-37): 1% riskda margin darajasi 0% ga tushishi uchun bitta savdo balansning hammasini yo'qotishi kerak; "
            "tekshiruv: har trialda eng katta bitta savdo zarari / balans.",
            "- Swap nominal qiymatlarda (v1.1 o'lchovi kutilmoqda).",
            "- OOS/hold-out bitta trialda natijasiz texnik tegilgan (D-078).", ""]
    rows = [[t, _pct((trials[t]["summary"] or {}).get("max_single_loss_fraction"), 3)] for t in ids]
    out += _table(["trial", "eng katta bitta savdo zarari / balans"], rows)
    out += ["## 8. Yaxlitlik (G0) xatolari", ""]
    bad = [(n, j["failures"]) for n, j in sorted(jobs.items()) if j["failures"]]
    if bad:
        for n, f in bad:
            out.append(f"- `{n}`: " + " | ".join(f))
    else:
        out.append("Hech bir ishda xato yo'q.")
    miss = ev["missing_required_jobs"]
    if miss:
        out += ["", f"Yo'q ishlar ({len(miss)}): " + ", ".join(f"`{m}`" for m in miss)]
    out += ["", "## 9. Kod va kirish SHA-256", ""]
    out += _table(["fayl", "SHA-256"], [[k, f"`{v}`"] for k, v in ev["code_sha256"].items()])
    return "\n".join(out) + "\n"
