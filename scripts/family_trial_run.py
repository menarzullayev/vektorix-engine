"""Run one trial of the second wave (F1..F4, 36 trials) as a batch job (used through research/tools/job_runner.py).

  family_trial_run.py --curated DIR --catalog C.json --window tierb|is --cost SS06A --swap SWAPCUR --out FILE.json
                      (--registry R.json --trial F2-EURUSD-k1.0 | --family F2 --symbol EURUSD --variant 1.0)
                      [--policy P0|P1|P2|P3] [--mode rehearsal|full] [--months FIRST:LAST] [--start-balance 10000]
                      [--gap GH|G50|G90|G99|GMAX|G50P|G90P|G99P|GMAXP]
                      [--swap SWAP0|SWAPCUR|SWAP2X|W1 [--rates policy_rates.csv (--w1-m SYMBOL=value | --w1-m-file m.json)]]
                      [--code-commit SHA] [--dataset-manifest FILE] [--w1-m-sha256 H --rates-sha256 H --catalog-sha256 H
                      --dataset-manifest-sha256 H] [--allow-is]

Windows: ``tierb`` = 2016-01..2017-03 (the stress table); ``is`` = trading from 2017-04 to 2021-12 with the warm-up months
before it (from 2016-10). ``is`` is REFUSED unless ``--allow-is`` is given; that flag is reserved for the approved IS wave
and nothing else may pass it. Months from 2022-01 (OOS, hold-out) are refused unconditionally, before any file is opened.

``--policy P3`` is the NON_CAUSAL veto view (duplicate-free ticks, as ``trials.run_trial``); it is run in the acceptance view only
and is never a headline result. ``--gap G90P`` (and G50P, G99P, GMAXP) is the REPORT-ONLY permanent-shift sensitivity (protocol 3.3).

``--mode rehearsal`` (default) stores counts and digests only: no trade list, no equity, no money figure.
``--mode full`` writes next to the JSON file the decision log (``.events.csv.gz``, ``.days.csv.gz``, ``.costs.csv.gz``), the trade
list with net USD after costs (``.trades.csv.gz``), the New York 17:00 day-end equity (``.equity.csv.gz``) and, for a ``*P`` gap view,
the permanent charges (``.gapperm.csv.gz``); the columns are in the JSON (``columns``). The JSON carries no performance figure except
the two inertness sums that full mode adds on purpose (the W1 swap total and, for a gap view, the extra loss against GH).

Safety of the output (PREFREEZE_AUDIT M-2, D-8): the job first takes ``<out>.lock`` (pid + process start time). A second copy of a job
whose first copy is still alive exits with code 75 and writes nothing; the lock of a killed copy is stale and is taken over (its
partial ``*.tmp*`` files are removed). Every file is written to ``*.tmp<pid>`` and renamed; the JSON comes last and marks completion.
Exit codes: 0 ok, 1 the run failed (error stored in the JSON), 2 refused (window, policy, arguments, changed input, missing provenance),
75 busy. Inputs announced by the manifest with ``--*-sha256`` are checked before anything runs, so a file replaced after the manifest was
written (the m file, the rate table, the catalogue, the dataset manifest) stops the job.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trial_run

from vektorix.adapters.market_data.exness_ingest import F_DUPLICATE
from vektorix.backtest import family_trials as ft
from vektorix.backtest import gap_stress, run_provenance, w1_swap
from vektorix.backtest import trials as trials_mod
from vektorix.backtest.data_policy import BLOCK_REASON, GapIndex, block_codes
from vektorix.backtest.f2_windows import holiday_closures
from vektorix.backtest.run_lock import BUSY_EXIT_CODE, RunBusy, RunLock, remove_leftovers

sha256_file = run_provenance.sha256_file
REFUSED_EXIT_CODE = 2


class Refusal(SystemExit):
    """A refusal: exit code 2 (not 1, which means 'the run failed'); ``str()`` is the message the tests and the log show."""

    def __init__(self, message: str) -> None:
        super().__init__(REFUSED_EXIT_CODE)
        self.message = message

    def __str__(self) -> str:
        return self.message


class Busy(SystemExit):
    def __init__(self, message: str) -> None:
        super().__init__(BUSY_EXIT_CODE)
        self.message = message

    def __str__(self) -> str:
        return self.message


def write_gz(path: Path, lines: list[str]) -> dict[str, Any]:
    tmp = path.with_name(f"{path.name}.tmp{os.getpid()}")
    with gzip.open(tmp, "wt", encoding="ascii", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    os.replace(tmp, path)
    return {"file": path.name, "rows": len(lines), "sha256_of_rows": ft.rows_sha256(lines)}


def check_expected(label: str, path: Path | None, expected: str | None) -> None:
    try:
        run_provenance.verify_expected_sha(label, path, expected)
    except run_provenance.ProvenanceError as exc:
        raise Refusal(f"REFUSED: {exc}") from exc


def load_w1(a: argparse.Namespace, symbol: str) -> tuple[w1_swap.W1Config | None, dict[str, Any] | None]:
    """The W1 configuration of ``--swap W1`` (policy rates + ``m``) and its provenance for the run JSON; ``(None, None)`` otherwise."""
    if a.swap != "W1":
        if a.rates or a.w1_m or a.w1_m_file or a.w1_m_sha256 or a.rates_sha256:
            raise Refusal("--rates / --w1-m / --w1-m-file / --w1-m-sha256 / --rates-sha256 belong to --swap W1 only")
        return None, None
    if not a.rates or not (a.w1_m or a.w1_m_file):
        raise Refusal("--swap W1 needs --rates and --w1-m SYMBOL=value (or --w1-m-file)")
    if a.w1_m and a.w1_m_sha256:
        raise Refusal("--w1-m-sha256 describes a file; a command-line --w1-m has no hash and cannot be announced by a manifest")
    check_expected("the policy-rate table", Path(a.rates), a.rates_sha256)
    check_expected("the m file", Path(a.w1_m_file) if a.w1_m_file else None, a.w1_m_sha256)
    m: dict[str, float] = {}
    source: dict[str, Any] = {}
    try:
        if a.w1_m_file:
            m, source = w1_swap.load_m_file(Path(a.w1_m_file))
        m |= w1_swap.parse_m_args(a.w1_m or [])
    except ValueError as exc:
        raise Refusal(f"REFUSED: {exc}") from exc
    if a.w1_m:
        source = {**source, "command_line": True}
    if symbol not in m:
        raise Refusal(f"--swap W1: no m for {symbol}")
    rates = w1_swap.PolicyRates.from_csv(Path(a.rates))
    cfg = w1_swap.W1Config(rates, m, source)
    return cfg, {"m": {symbol: m[symbol]}, "m_source": source, "rates_sha256": rates.sha256, "rates_file": Path(a.rates).name,
                 "note": "a model, not a historical swap; m is an annual fraction"}


def resolve(a: argparse.Namespace) -> tuple[str, str, str, str, str | None]:
    """(trial id, family, symbol, variant value, registry sha256) from ``--trial`` + ``--registry`` or the explicit triple."""
    if a.trial:
        if not a.registry or a.family or a.symbol or a.variant:
            raise Refusal("--trial needs --registry and excludes --family / --symbol / --variant")
        reg = ft.load_registry_v3(Path(a.registry))
        if a.trial not in reg:
            raise Refusal(f"trial {a.trial} is not in the registry")
        t = reg[a.trial]
        return a.trial, t["strategy"], t["instrument"], t["variant"]["value"], sha256_file(Path(a.registry))
    if not (a.family and a.symbol and a.variant):
        raise Refusal("give --trial + --registry, or --family + --symbol + --variant")
    return ft.trial_id(a.family, a.symbol, a.variant), a.family, a.symbol, a.variant, None


class Inputs:
    """The tick arrays of a run (loaded again for the GH counterfactual of the gap views)."""

    def __init__(self, a: argparse.Namespace, symbol: str, months: list[str], gap_index: GapIndex) -> None:
        self.a, self.symbol, self.months, self.gap_index = a, symbol, months, gap_index
        self.dropped = 0
        self.flagged: dict[str, int] = {}

    def load(self) -> tuple[Any, Any, Any, int, Any]:
        a = self.a
        ts, bid, ask, digits = trials_mod.load_ticks(Path(a.curated), self.symbol, self.months)
        flags = trials_mod.load_flags(Path(a.curated), self.symbol, self.months) if a.policy != "P0" else None
        if a.policy == "P3" and flags is not None:  # as trials.run_trial: the duplicate-free view (SS-09), NON_CAUSAL veto only
            keep = (flags & F_DUPLICATE) == 0
            self.dropped = int(len(keep) - keep.sum())
            ts, bid, ask, flags = ts[keep], bid[keep], ask[keep], flags[keep]
        blocked = None
        if flags is not None:
            blocked = block_codes(a.policy, flags, ts, self.gap_index)
            codes, counts = np.unique(blocked[blocked != 0], return_counts=True)
            self.flagged = {BLOCK_REASON[int(c)]: int(n) for c, n in zip(codes, counts, strict=True)}
        return ts, bid, ask, digits, blocked


def extra_loss_vs_gh(a: argparse.Namespace, inputs: Inputs, exe: ft.Execution, trades: list[Any], family: str, symbol: str, value: str,
                     digits: int, windows: list[Any], trade_from: int, gap_index: GapIndex, w1: w1_swap.W1Config | None,
                     charges: list[Any]) -> dict[str, Any]:
    """Protocol 4: the extra loss of a gap view against the historical gap, in USD (positive = worse). When the stress touched no
    position, no entry and no cost, the logs are identical and the answer is exactly 0; otherwise the GH run is repeated on freshly
    loaded ticks (the memory of the stressed run is not shared)."""
    inert = not any(e[2] == "SKIP" and e[7] == "SKIPPED_BLOCKED:GAP_OPEN" for e in exe.log.events) and not charges
    positions = gap_stress.pair_positions(exe.log.events)
    touched = gap_stress.counters(positions, exe.shifts, exe.bid, exe.ask)["positions_with_s_gt_0"] if exe.shifts else 0
    if inert and touched == 0:
        return {"usd": 0.0, "method": "identical_logs", "note": "no position, entry or cost was touched by the shifted ticks"}
    ts, bid, ask, digits2, blocked = inputs.load()
    ref = ft.execute(family, symbol, value, ts, bid, ask, digits2, windows, gap_index.in_gap, a.cost, a.swap, blocked, trade_from, a.start_balance,
                     gap="GH", w1=w1)
    base = sum(t.net_usd for t in ft.trades_of(ref.log, symbol, digits))
    stressed = sum(t.net_usd for t in trades)
    return {"usd": base - stressed, "method": "rerun_gh", "trades_gh": len(ref.log.costs)}


class Prepared:
    """Everything that can be REFUSED, decided before the lock is taken and before anything is created (no folder, no lock, no file)."""

    def __init__(self, a: argparse.Namespace) -> None:
        try:
            self.plan = ft.plan_window(a.window, a.months, a.allow_is)  # first thing: refuses before any file or registry is opened
        except PermissionError as exc:
            raise Refusal(str(exc)) from exc
        if a.policy not in ft.POLICIES:
            raise Refusal(f"REFUSED: policy {a.policy}; the F families run {ft.POLICIES}")
        if a.gap not in gap_stress.GAP_VIEWS:
            raise Refusal(f"REFUSED: gap view {a.gap}; the choices are {gap_stress.GAP_VIEWS}")
        self.tid, self.family, self.symbol, self.value, self.registry_sha = resolve(a)
        self.w1, self.w1_meta = load_w1(a, self.symbol)
        check_expected("the gap catalogue", Path(a.catalog), a.catalog_sha256)
        try:
            self.dataset = run_provenance.dataset_manifest(Path(a.curated), a.dataset_manifest)
            self.ledger = run_provenance.ledger_fields(a.code_commit)
        except run_provenance.ProvenanceError as exc:
            raise Refusal(f"REFUSED: {exc}") from exc
        if a.dataset_manifest_sha256 and self.dataset["sha256"] != a.dataset_manifest_sha256:
            raise Refusal(f"REFUSED: the dataset manifest {self.dataset['file']} changed after the manifest was written")


def run(a: argparse.Namespace, prep: Prepared | None = None) -> dict[str, Any]:
    prep = prep or Prepared(a)
    plan, tid, family, symbol, value, registry_sha = prep.plan, prep.tid, prep.family, prep.symbol, prep.value, prep.registry_sha
    w1, w1_meta, dataset, ledger = prep.w1, prep.w1_meta, prep.dataset, prep.ledger
    months = list(plan.months)
    out: dict[str, Any] = {
        "trial": tid, "family": family, "strategy": family.lower(), "symbol": symbol, "variant": value, "param": ft.PARAM_NAME[family],
        "spec_version": ft.SPEC_VERSION[family], "window": plan.window, "months": [plan.first, plan.last],
        "trade_from": plan.trade_from_month, "cost": a.cost, "swap": a.swap, "gap": a.gap, "policy": a.policy, "engine": "reference", "mode": a.mode,
        "gold_heavy": False, "start_balance": a.start_balance, "allow_is": bool(a.allow_is), "oos_opened": False,
        "outcomes_in_json": False, "registry_sha256": registry_sha, "w1": w1_meta, "dataset_manifest": dataset, "ledger": ledger, "error": None}
    t0 = time.perf_counter()
    try:
        catalog_path = Path(a.catalog)
        out["catalog_sha256"] = sha256_file(catalog_path)
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        gap_index = GapIndex.from_catalog(catalog, symbol)
        windows = ft.build_days(family, months, holiday_closures(catalog, symbol), symbol)
        inputs = Inputs(a, symbol, months, gap_index)
        ts, bid, ask, digits, blocked = inputs.load()
        out["duplicate_rows_dropped"] = inputs.dropped
        if inputs.flagged:
            out["policy_flagged_ticks"] = inputs.flagged
        trade_from_ms = None if plan.trade_from_month is None else ft.month_start_ms(plan.trade_from_month)
        trade_from = 0 if trade_from_ms is None else int(np.searchsorted(ts, trade_from_ms, side="left"))
        if plan.window == "is":
            need, have = ft.required_warmup_bars(family, value), ft.warmup_bars_available(ts, windows, int(trade_from_ms or 0))
            out["warmup_bars"] = {"required": need, "available": have}
            if have < need:
                raise ValueError(f"warm-up: {have} bars before {plan.trade_from_month}, {family} {value} needs {need}")
        exe = ft.execute(family, symbol, value, ts, bid, ask, digits, windows, gap_index.in_gap, a.cost, a.swap, blocked, trade_from,
                         a.start_balance, gap=a.gap, closures=gap_stress.closures_of(catalog, symbol), w1=w1)
        charges = ft.book_permanent_charges(exe, symbol, digits)  # G*P: report-only, changes the costs rows before they are hashed
        out["gap_stress"] = exe.gap or {"view": "GH", "delta_points": None}
        out["gap_permanent"] = {"charged_positions": len({c[0] for c in charges}), "charges": len(charges)} if exe.permanent else None
        full = a.mode == "full"
        out["inertness"] = ft.inertness(exe, symbol, digits, full)
        out |= {"digits": digits, "scenario": exe.scenario, "ticks": len(ts), "first_ms": exe.first_ms, "last_ms": exe.last_ms,
                "trade_from_tick": trade_from, "table_days": len(windows)}
        out |= ft.event_counts(exe.log)
        events, days, cost_rows = ft.rows(exe.log.events), ft.rows(exe.log.days), ft.rows(exe.log.costs)
        out["days"] = len(days)
        out["log_sha256"] = ft.combined_sha256(events, days, cost_rows)
        tables = {"events": events, "days": days, "costs": cost_rows}
        if full:
            trades = ft.trades_of(exe.log, symbol, digits)
            by_exit: dict[int, float] = {}
            for exit_tick, *_rest, usd in charges:
                by_exit[exit_tick] = by_exit.get(exit_tick, 0.0) + usd
            rec = ft.reconcile_family(trades, exe.costs, extra_commission=by_exit)
            out["reconciliation"] = {"ok": rec.ok, "n_trades": rec.n_trades, "max_abs_residual": rec.max_abs_residual,
                                     "max_model_residual": rec.max_model_residual, "model_mismatches": rec.model_mismatches}
            tables["trades"] = ft.rows(ft.trade_rows(trades))
            tables["equity"] = ft.rows(ft.equity_rows(trades, exe, digits, symbol, a.start_balance, trade_from_ms))
            tags = list(ft.LOG_TAGS)
            if exe.permanent:
                tables["gapperm"] = ft.rows([(c[0], c[1], c[2], c[3], c[4], c[5]) for c in charges])
                tags.append("gapperm")
                out["gap_permanent"] = {**(out["gap_permanent"] or {}), "usd_total": float(sum(c[5] for c in charges))}
            out["n_trades"] = len(trades)
            if exe.gap:
                out["extra_loss_vs_gh"] = extra_loss_vs_gh(a, inputs, exe, trades, family, symbol, value, digits, windows, trade_from, gap_index, w1, charges)
                out["outcomes_in_json"] = True
            base = Path(a.out).with_suffix("")
            base.parent.mkdir(parents=True, exist_ok=True)
            out["log_files"] = {tag: write_gz(Path(f"{base}.{tag}.csv.gz"), tables[tag]) for tag in tags}
            out["columns"] = {"trades": list(ft.TRADE_COLUMNS), "equity": list(ft.EQUITY_COLUMNS), "gapperm": list(ft.GAPPERM_COLUMNS)}
    except Exception as exc:  # the error is the result of a run; it is stored, not hidden
        out["error"] = f"{type(exc).__name__}: {exc}"
        out["traceback_tail"] = traceback.format_exc().strip().splitlines()[-6:]
    out["seconds"] = round(time.perf_counter() - t0, 1)
    out["peak_memory_mb"] = trial_run.peak_memory_mb()
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("curated", "catalog", "cost", "swap", "out"):
        ap.add_argument(f"--{name}", required=True)
    ap.add_argument("--window", required=True, choices=("tierb", "is"))
    ap.add_argument("--registry", default=None)
    ap.add_argument("--trial", default=None)
    ap.add_argument("--family", default=None, choices=(None, *ft.FAMILIES))
    ap.add_argument("--symbol", default=None, choices=(None, *ft.SYMBOLS))
    ap.add_argument("--variant", default=None)
    ap.add_argument("--policy", default="P0")
    ap.add_argument("--mode", default="rehearsal", choices=("rehearsal", "full"))
    ap.add_argument("--months", default=None, help="FIRST:LAST inside the window (default: the whole window)")
    ap.add_argument("--start-balance", type=float, default=10_000.0)
    ap.add_argument("--gap", default="GH", help="G-stress view: GH (historical) | G50 | G90 | G99 | GMAX | G50P | G90P | G99P | GMAXP (report only)")
    ap.add_argument("--rates", default=None, help="policy_rates.csv (bank,announced,effective,lower,upper,rate,source_url); for --swap W1")
    ap.add_argument("--w1-m", action="append", default=None, help="SYMBOL=value, annual fraction (repeatable); for --swap W1")
    ap.add_argument("--w1-m-file", default=None, help="JSON with m per instrument (scripts/calibrate_w1.py output or a plain mapping)")
    ap.add_argument("--dataset-manifest", default=None, help="dataset manifest to hash (default: the highest INGESTION_MANIFEST*.json in --curated)")
    ap.add_argument("--code-commit", default=None, help="git commit of the code (for a machine without git; env VX_CODE_COMMIT also works)")
    for name in ("w1-m", "rates", "catalog", "dataset-manifest"):
        ap.add_argument(f"--{name}-sha256", default=None, help=f"SHA-256 the {name} input had when the manifest was written; a change stops the job")
    ap.add_argument("--allow-is", action="store_true", help="RESERVED for the approved IS wave; opens trading from 2017-04")
    a = ap.parse_args(argv)
    path = Path(a.out)
    prep = Prepared(a)  # every refusal happens here: nothing is created, not even the folder or the lock
    lock = RunLock(path.with_suffix(".lock"))
    try:
        lock.acquire()
    except RunBusy as exc:
        raise Busy(f"BUSY: {exc}") from exc
    try:
        if lock.took_over_stale:
            remove_leftovers(path.with_suffix(""))
        out = run(a, prep)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.tmp{os.getpid()}")
        tmp.write_text(json.dumps(out, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        print(f"{out['trial']} {a.cost}/{a.swap}/{a.gap}/{a.policy} {a.window}: {out['seconds']} s, error={out['error']}")
        return 1 if out["error"] else 0
    finally:
        lock.release()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Refusal, Busy) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(exc.code)
