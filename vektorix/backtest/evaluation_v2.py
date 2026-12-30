"""Evaluation of the second in-sample wave (36 trials, F1..F4): gates G0..G8 of ``evaluation`` plus G9.

Reuses ``metrics`` (trades, equity, metric table), ``selection_stats`` (SPA, PBO, DSR, bootstrap), ``report_guard`` (G6) and the
gate / wave functions of ``evaluation``; it adds only what the wave-2 files need:

* the file layout of ``scripts/family_trial_run.py --mode full`` (events, days, costs, trades, equity; the equity file carries
  the day-end quotes, so no tick data and no ``dayends`` cache step are needed here);
* the registry of ``TRIAL_REGISTRY_v3`` (ids such as ``F2-EURUSD-k1.0``; the file name of a result is not parsed, its JSON names its job);
* **P3** (NON_CAUSAL, duplicate-free ticks) is run in the acceptance view only. It enters G6 as a VETO (``report_guard``): it can turn a
  stable trial into DATA-SENSITIVE and can never rescue a trial that failed any gate. It is NOT part of G9 (shown in the report only);
* **G9**: the share of data-defect exits (``DATA_DEFECT``, ``SL_DATA_DEFECT``, ``TP_DATA_DEFECT``) among the entries. A job whose
  share is MORE than 2% (exact rational: ``defects * 50 > entries``; 2/100 passes, 3/100 fails) is ``UNEXPLAINED``. The share is
  counted per job, i.e. per (trial, engine, cost view, swap, policy) and never pooled (D-103). Which jobs the gate reads is the
  parameter ``g9_scope``: ``gate_views`` (default and the preregistered value: acceptance, G3 cost view and P2, each counted on its own, one of them above 2% fails; P3 is excluded)
  or ``acceptance`` (DIAGNOSTIC ONLY, not for the preregistration);
* the view names as PARAMETERS (``accept_cost``, ``accept_swap``, ``g3_cost``): the DEFAULT is the pre-registered Cost Model v2 view
  S2 (SS06A) + W1 + G90 (acceptance), SS06B + W1 + G90 (G3), the same view under P2 (G6) and P3 (veto); the first-wave view (``legacy``) stays
  as a diagnostic;
* DSR ``N`` is the ``dsr_n_total`` of the registry (96 = 60 + 36, D-108); ``--n-trials`` may only RAISE it above the number of registered
  trials (0 or fewer than 36 is an error, never a silent fallback). The variance of the Sharpe ratios behind the expected maximum comes
  from the columns of THIS wave only (the first wave's Sharpe ratios are not part of it): the report says so;
* **one wave, one set of inputs** (D-114, H-1): every result file records the m file, the rate table, the catalogue, the dataset manifest,
  the code (every file digest + git commit + tree state) and the environment (python, numpy, NautilusTrader, ``pip freeze`` digest). A job
  whose value differs from the rest of the wave (or from the value pinned in ``ParamsV2.expect``), or lacks one, gets a G0 failure with the
  reason, so its trial is UNEXPLAINED. ``require_final_m`` additionally demands ``status FINAL`` of the m file;
* the sensitivity table (S0 / S1 / S2 x W0 / W1 / W2 at the acceptance gap, and the gap views) is REPORT ONLY (D-089 condition 1: S2 is
  never shown alone); it never enters a gate.

The report keeps every trial, rejected ones included, and every number is a FACT column; INFERENCE is added by a human.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest import evaluation as ev
from vektorix.backtest import family_trials as ft
from vektorix.backtest import gap_stress, w1_swap
from vektorix.backtest import metrics as mx
from vektorix.backtest import report_guard as rg

SCHEMA = "is_evaluation_v2/1"
GATES_V2 = (*ev.GATES, "G9")
GATE_NAMES_V2 = {**ev.GATE_NAMES, "G9": "data-defect share"}
GATE_LABEL_V2 = {**ev.GATE_LABEL, "G9": "UNEXPLAINED"}
G9_MAX_SHARE = Fraction(2, 100)
DSR_N_DEFAULT = 96  # the value the draft registry carries (dsr_n_total); the registry, not this constant, decides
MODEL_TOLERANCE = 1e-6  # the log files hold money with 6 decimals
INERTNESS_SUM_TOLERANCE = 1e-5
SENSITIVITY_COSTS = ("V2S0", "V2S1", "SS06A")  # S0 / S1 / S2 (S2 = the existing SS06A: spread x1.5, 10 points FX / 0.5 x spread gold slippage)
SENSITIVITY_SWAPS = ("SWAP0", "W1", "SWAPCUR")  # W0 / W1 / W2
SENSITIVITY_GAPS = ("GH", "G50", "G99", "GMAX", "G90P")  # next to the acceptance gap view (report only)
G9_SCOPES = ("gate_views", "acceptance")


#: named acceptance views: (acceptance cost, swap, gap, G3 cost). ``s2_w1_g90`` is the pre-registered one (Cost Model v2: S2 = the
#: existing SS06A, W1 swap, G90 gap stress; G3 = SS06B + W1 + G90); ``legacy`` is the first-wave view kept for DIAGNOSTICS.
VIEW_PRESETS: dict[str, tuple[str, str, str, str]] = {"s2_w1_g90": ("SS06A", "W1", "G90", "SS06B"), "legacy": ("SS06A", "SWAPCUR", "GH", "SS06B")}
DEFAULT_PRESET = "s2_w1_g90"


@dataclass(frozen=True, order=True)
class ViewG(ev.View):
    """``evaluation.View`` plus the gap view; the job name gets the gap code after the swap (``.G90``) unless it is ``GH``."""

    gap: str = "GH"

    def label(self) -> str:
        parts = [self.engine, self.cost, self.swap]
        if self.gap != "GH":
            parts.append(self.gap)
        if self.policy != "P0":
            parts.append(self.policy)
        return ".".join(parts)


@dataclass(frozen=True)
class ParamsV2(ev.Params):
    n_trials: int | None = None  # None: the registry's dsr_n_total; an explicit value must be >= the number of registered trials
    accept_cost: str = VIEW_PRESETS[DEFAULT_PRESET][0]
    accept_swap: str = VIEW_PRESETS[DEFAULT_PRESET][1]
    accept_gap: str = VIEW_PRESETS[DEFAULT_PRESET][2]
    g3_cost: str = VIEW_PRESETS[DEFAULT_PRESET][3]  # the cost view G3 reads (expectancy > 0), same swap and gap as the acceptance view
    rates_path: str | None = None  # policy_rates.csv; needed to recompute a W1 swap (its SHA-256 must equal the one in the result file)
    g9_scope: str = "gate_views"  # preregistered; "acceptance" is a DIAGNOSTIC (it ignores G3 and P2) and must not be used for the prereg
    require_runner_state: bool = True
    require_final_m: bool = False  # the prereg run must set it: an m file that is not status FINAL fails G0
    max_edge_closures: int = 2  # closures that straddle the first / last tick of the data (benign: the opening or the tick before is not loaded)
    expect: Mapping[str, str] = field(default_factory=dict)  # pinned wave values: catalog_sha256, rates_sha256, m_sha256:SYMBOL, dataset_manifest_sha256, git_commit

    @classmethod
    def preset(cls, name: str, **kw: Any) -> ParamsV2:
        cost, swap, gap, g3 = VIEW_PRESETS[name]
        return cls(accept_cost=cost, accept_swap=swap, accept_gap=gap, g3_cost=g3, **kw)


def views_v2(p: ParamsV2) -> dict[str, ViewG]:
    """Acceptance, the G3 cost view, the strict policy P2 (G6) and the P3 veto view (acceptance cost view only; never a headline)."""
    acc = ViewG(engine=p.engine, cost=p.accept_cost, swap=p.accept_swap, policy="P0", gap=p.accept_gap)
    return {"acceptance": acc, "ss06b": replace(acc, cost=p.g3_cost), "p2": replace(acc, policy="P2"), "p3": replace(acc, policy="P3")}


# ---------------------------------------------------------------------------------------------------------------------
# G9


def g9_assess(entries: int, defects: int) -> dict[str, Any]:
    """Share of data-defect exits among the entries; ``unexplained`` iff it is MORE than 2% (exact)."""
    if entries < 0 or defects < 0:
        raise ValueError("counts cannot be negative")
    if defects > entries:
        raise ValueError(f"{defects} data-defect exits but only {entries} entries")
    share = None if entries == 0 else defects / entries
    return {"entries": entries, "data_defect_exits": defects, "share": share, "share_text": f"{defects}/{entries}",
            "unexplained": entries > 0 and Fraction(defects, entries) > G9_MAX_SHARE}


def g9_of_event_rows(events: Sequence[Sequence[Any]]) -> dict[str, Any]:
    entries = sum(1 for e in events if e[2] == "ENTRY")
    defects = sum(1 for e in events if e[2] == "EXIT" and e[7] in ft.DATA_DEFECT_REASONS)
    return g9_assess(entries, defects)


@dataclass
class JobResultV2(ev.JobResult):
    g9: dict[str, Any] | None = None
    trade_count: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _gate(gate: str, value: Any, threshold: Any, passed: bool, note: str = "") -> dict[str, Any]:
    return {"id": gate, "name": GATE_NAMES_V2[gate], "value": value, "threshold": threshold, "passed": bool(passed), "note": note}


def gate_g9(views: Mapping[str, JobResultV2 | None], scope: str = "gate_views") -> dict[str, Any]:
    """G9 of one trial. ``views``: acceptance / ss06b / p2 jobs (``None`` = missing). Missing acceptance counts => not passed."""
    if scope not in G9_SCOPES:
        raise ValueError(f"g9_scope must be one of {G9_SCOPES}")
    names = ("acceptance",) if scope == "acceptance" else ("acceptance", "ss06b", "p2")
    per: dict[str, Any] = {}
    failing: list[str] = []
    absent: list[str] = []
    for key in names:
        job = views.get(key)
        if job is None or job.g9 is None:
            per[key] = None
            absent.append(key)
            continue
        per[key] = {"job": job.name, **job.g9}
        if job.g9["unexplained"]:
            failing.append(job.name)
    acc = per.get("acceptance")
    thr = {"max_share": "2/100", "rule": "UNEXPLAINED when data_defect_exits / entries > 2/100", "scope": scope}
    if acc is None:
        return _gate("G9", per, thr, False, "no event log of the acceptance view")
    note = f"{acc['share_text']} in the acceptance view" + ("; entries = 0" if acc["entries"] == 0 else "")
    if failing:
        note = f"UNEXPLAINED in: {failing}; " + note
    if absent:  # D-114 L-12: a view the gate reads without an event log cannot be waved through
        note = f"no event log in the view(s) {absent}; " + note
    return _gate("G9", per, thr, not failing and not absent, note)


# ---------------------------------------------------------------------------------------------------------------------
# registry


@dataclass(frozen=True)
class RegistryV3(ev.Registry):
    dsr_n_total: int | None = None


def load_registry_v3(path: Path) -> RegistryV3:
    reg = ft.load_registry_v3(path)  # validates ids, count
    raw = json.loads(path.read_text(encoding="utf-8"))
    trials = tuple(sorted(reg.values(), key=lambda t: t["id"]))
    if "is" not in raw.get("windows", {}):
        raise ValueError("trial registry: no 'is' window")
    return RegistryV3(ev.file_sha256(path), trials, dict(raw["windows"]), raw.get("dsr_n_total"))


def resolve_n_trials(params: ParamsV2, reg: RegistryV3) -> int:
    """DSR N: ``--n-trials`` or the registry's ``dsr_n_total``; never fewer than the registered trials, never a silent fallback."""
    n = params.n_trials if params.n_trials is not None else reg.dsr_n_total
    if n is None:
        raise ValueError("DSR N is not set: give --n-trials or put dsr_n_total in the registry")
    if n < len(reg.ids()):
        raise ValueError(f"DSR N = {n} is below the {len(reg.ids())} registered trials (N counts every trial ever tried; 0 is not a default)")
    return int(n)


# ---------------------------------------------------------------------------------------------------------------------
# one result file


@dataclass
class _Ctx:
    root: Path
    registry: RegistryV3
    params: ParamsV2
    trade_from_ms: int
    trade_from_month: str
    window_last: str
    accept: ev.View


def _read_lines(path: Path) -> list[str]:
    return ev._read_lines(path)


def _equity_parse(lines: Sequence[str]) -> tuple[list[int], list[int], list[int], list[int], list[float]]:
    ends, days, bids, asks, eq = [], [], [], [], []
    for line in lines:
        c = line.split(",")
        if len(c) != len(ft.EQUITY_COLUMNS):
            raise mx.LogError(f"equity row with {len(c)} columns: {line}")
        ends.append(int(c[0]))
        days.append(int(c[1]))
        bids.append(int(c[2]))
        asks.append(int(c[3]))
        eq.append(float(c[4]))
    return ends, days, bids, asks, eq


def fingerprint_of(meta: Mapping[str, Any], symbol: str) -> dict[str, Any]:
    """The values that must be the same in every job of a wave (H-1): input hashes, code, tree state, environment, and for a W1 job the
    rate table, the m file (hash, status, the value for the symbol)."""
    led = meta.get("ledger") or {}
    env = led.get("environment") or {}
    code = led.get("code_sha256")
    ds = meta.get("dataset_manifest") or {}
    fp: dict[str, Any] = {
        "catalog_sha256": meta.get("catalog_sha256"), "dataset_manifest_sha256": ds.get("sha256"), "git_commit": led.get("git_commit"),
        "git_dirty": (led.get("git_state") or {}).get("dirty"),
        "code_sha256": None if not code else hashlib.sha256(json.dumps(code, sort_keys=True).encode()).hexdigest(),
        "python": env.get("python"), "numpy": env.get("numpy"), "nautilus_trader": env.get("nautilus_trader"), "pip_freeze_sha256": env.get("pip_freeze_sha256")}
    if meta.get("swap") == "W1":
        w1 = meta.get("w1") or {}
        src = w1.get("m_source") or {}
        fp |= {"rates_sha256": w1.get("rates_sha256"), "m_sha256": src.get("sha256"), "m_status": src.get("status"),
               f"m_value:{symbol}": (w1.get("m") or {}).get(symbol)}
    return fp


#: fields that may legitimately be absent: the nautilus version when NautilusTrader is not installed, the dirty flag where there is no git
OPTIONAL_FINGERPRINT = ("nautilus_trader", "git_dirty", "m_status")


def check_wave_consistency(jobs: Mapping[str, JobResultV2], params: ParamsV2) -> dict[str, Any]:
    """Every job of the wave must carry the same inputs, code and environment (H-1, D-8). A deviating or missing value is a G0 failure of
    that job, with the field named. The reference is the value pinned in ``params.expect`` or, without a pin, the most common one.
    Returns the reference values and the deviations for the report."""
    groups: dict[str, Counter[Any]] = {}
    for j in jobs.values():
        for field_name, value in (j.extra.get("fingerprint") or {}).items():
            if value is not None:
                groups.setdefault(field_name, Counter())[json.dumps(value, sort_keys=True)] += 1
    reference: dict[str, Any] = {}
    for name, cnt in groups.items():
        pinned = params.expect.get(name)
        reference[name] = json.dumps(pinned, sort_keys=True) if pinned is not None else sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    deviations: list[dict[str, Any]] = []
    for j in jobs.values():
        fp = j.extra.get("fingerprint")
        if fp is None:
            continue
        for name, value in fp.items():
            if value is None:
                if name in OPTIONAL_FINGERPRINT and name not in params.expect:
                    continue
                j.failures.append(f"provenance: {name} is missing in the result file")
                deviations.append({"job": j.name, "field": name, "found": None})
            elif json.dumps(value, sort_keys=True) != reference.get(name):
                shown = str(value)[:16]
                j.failures.append(f"wave consistency: {name} = {shown} differs from the wave's {str(json.loads(reference[name]))[:16]}"
                                  + (" (pinned)" if name in params.expect else ""))
                deviations.append({"job": j.name, "field": name, "found": value})
        if params.require_final_m and "m_status" in fp and fp["m_status"] != "FINAL":
            j.failures.append(f"the m file status is {fp['m_status']!r}, FINAL is required")
            deviations.append({"job": j.name, "field": "m_status", "found": fp["m_status"]})
        if "m_sha256" in fp and fp["m_sha256"] is None and (j.extra.get("w1") or {}).get("m_source", {}).get("command_line"):
            j.failures.append("the m was given on the command line: no file hash can pin it")
    return {"reference": {k: json.loads(v) for k, v in sorted(reference.items())}, "deviations": deviations, "jobs_checked": sum(
        1 for j in jobs.values() if j.extra.get("fingerprint") is not None)}


def _w1_of(ctx: _Ctx, meta: Mapping[str, Any], symbol: str, fails: list[str]) -> w1_swap.W1Config | None:
    """The W1 configuration a result file was run with, rebuilt from its recorded ``m`` and the rates file (hash-checked)."""
    if meta.get("swap") != "W1":
        return None
    info = meta.get("w1") or {}
    if not ctx.params.rates_path:
        raise ValueError("a W1 job needs the policy-rate table (--rates)")
    rates = w1_swap.PolicyRates.from_csv(Path(ctx.params.rates_path))
    if rates.sha256 != info.get("rates_sha256"):
        fails.append("the policy-rate table given differs from the one the run used (rates_sha256)")
    m = {k: float(v) for k, v in (info.get("m") or {}).items()}
    if symbol not in m:
        raise ValueError(f"the result file records no m for {symbol}")
    return w1_swap.W1Config(rates, m)


def _check_inertness(meta: Mapping[str, Any], cost_rows: Sequence[Sequence[Any]], fails: list[str]) -> None:
    """The counters that can be recomputed from the cost rows (rollovers crossed, W1 swap sum) must equal the ones in the result file (D-3)."""
    inert = meta.get("inertness")
    if not isinstance(inert, dict):
        fails.append("the result file has no inertness counters")
        return
    got = {"trades_total": len(cost_rows), "trades_across_rollover": sum(1 for c in cost_rows if int(c[3]) > 0),
           "swap_weight_total": sum(int(c[3]) for c in cost_rows)}
    for k, v in got.items():
        if inert.get(k) != v:
            fails.append(f"inertness {k}: the result file says {inert.get(k)}, the cost rows give {v}")
    swap_sum = float(sum(float(c[4]) for c in cost_rows))
    if abs(float(inert.get("w1_swap_sum_usd", float("nan"))) - swap_sum) > INERTNESS_SUM_TOLERANCE * max(1, len(cost_rows)):
        fails.append(f"inertness w1_swap_sum_usd: the result file says {inert.get('w1_swap_sum_usd')}, the cost rows give {swap_sum}")


EQUITY_BASE_TOLERANCE = 1e-5  # USD: the 6-decimal rounding of the stored day-end equity and float noise
LOG_ROUNDING_PER_TRADE = 1e-6  # USD: swap and commission are logged with 6 decimals (<= 5e-7 each per trade)


def equity_tolerance(n_trades: int) -> float:
    """Bound for |stored - recomputed| day-end equity (prereg-v3.1 correction, D-119).

    The engine books swap and commission at full precision, the ``costs`` log keeps them with 6 decimals and the
    recomputation reads the log, so the rounding errors of all closed trades add up (at most 1e-6 USD per trade). The
    v3 bound (a flat 1e-5) was crossed by that drift alone in a W1 run with 289 trades. Any real defect (a wrong fill,
    swap or a missing trade) is orders of magnitude larger than this bound."""
    return EQUITY_BASE_TOLERANCE + LOG_ROUNDING_PER_TRADE * max(0, n_trades)


def load_job_v2(ctx: _Ctx, json_path: Path) -> JobResultV2:
    """Read and check ONE result file of ``family_trial_run.py --mode full``; every failure is collected, nothing is raised."""
    name = json_path.stem
    try:
        meta = json.loads(json_path.read_text(encoding="utf-8"))
        if not isinstance(meta, dict):
            raise ValueError("not a JSON object")
        trial = str(meta["trial"])
        view = ViewG(str(meta["engine"]), str(meta["cost"]), str(meta["swap"]), str(meta["policy"]), bool(meta["gold_heavy"]), str(meta.get("gap", "GH")))
        symbol = str(meta["symbol"])
    except (OSError, ValueError, KeyError) as exc:
        return JobResultV2(name, None, None, [f"unreadable result file: {type(exc).__name__}: {exc}"])
    job = JobResultV2(name, trial, view, [])
    fails = job.failures
    job.files["json"] = ev.file_sha256(json_path)
    job.extra = {"gap": meta.get("gap", "GH"), "gap_stress": meta.get("gap_stress"), "w1": meta.get("w1"), "catalog_sha256": meta.get("catalog_sha256"),
                 "dataset_manifest": meta.get("dataset_manifest"), "code_sha256": (meta.get("ledger") or {}).get("code_sha256"),
                 "git_commit": (meta.get("ledger") or {}).get("git_commit"), "environment": (meta.get("ledger") or {}).get("environment"),
                 "git_state": (meta.get("ledger") or {}).get("git_state"), "inertness": meta.get("inertness"),
                 "extra_loss_vs_gh": meta.get("extra_loss_vs_gh"), "gap_permanent": meta.get("gap_permanent"),
                 "fingerprint": fingerprint_of(meta, symbol)}
    permanent = gap_stress.base_view(view.gap)[1] if view.gap in gap_stress.GAP_VIEWS else False
    if view.gap != "GH":
        gs = meta.get("gap_stress") or {}
        if gs.get("closures_missing"):
            fails.append(f"gap stress: {gs['closures_missing']} closure(s) inside the data were silently not stressed (edge ticks not found)")
        if gs.get("closures_at_data_edge", 0) > ctx.params.max_edge_closures:
            fails.append(f"gap stress: {gs['closures_at_data_edge']} closures at the data edge, at most {ctx.params.max_edge_closures} are expected")
    if name != ev.job_name(trial, view):
        fails.append(f"the file name does not match its content (expected {ev.job_name(trial, view)})")
    reg = {t["id"]: t for t in ctx.registry.trials}.get(trial)
    if reg is None:
        fails.append("trial is not in the registry")
    else:
        if reg["instrument"] != symbol:
            fails.append(f"symbol {symbol} differs from the registered instrument {reg['instrument']}")
        if reg["strategy"] != meta.get("family"):
            fails.append(f"family {meta.get('family')} differs from the registered {reg['strategy']}")
        if reg["variant"]["value"] != meta.get("variant"):
            fails.append(f"variant {meta.get('variant')} differs from the registered {reg['variant']['value']}")
    if ctx.params.require_runner_state:
        try:
            status = json.loads((ctx.root / "_runner" / "state" / f"{name}.json").read_text(encoding="utf-8")).get("status")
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
    if meta.get("trade_from") != ctx.trade_from_month:
        fails.append(f"trade_from is {meta.get('trade_from')!r}, expected {ctx.trade_from_month!r}")
    months = meta.get("months") or ["", ""]
    if months[1] != ctx.window_last or not months[0] <= ctx.trade_from_month:
        fails.append(f"the run loaded {months[0]}..{months[1]}, the window needs warm-up before {ctx.trade_from_month} and ends {ctx.window_last}")
    if meta.get("log_files") is None:
        if not meta.get("error"):
            fails.append("no log_files (not a full-mode result)")
        return job
    lines: dict[str, list[str]] = {}
    tags = [*ft.LOG_TAGS, *(["gapperm"] if permanent else [])]
    for tag in tags:
        entry = meta["log_files"].get(tag) or {}
        path = json_path.parent / str(entry.get("file", f"missing-{tag}"))
        try:
            lines[tag] = _read_lines(path)
            job.files[tag] = ev.file_sha256(path)
        except (OSError, EOFError, UnicodeDecodeError) as exc:
            fails.append(f"{tag} log unreadable: {type(exc).__name__}: {exc}")
            continue
        if len(lines[tag]) != entry.get("rows"):
            fails.append(f"{tag} log has {len(lines[tag])} rows, the result file says {entry.get('rows')}")
        if ft.rows_sha256(lines[tag]) != entry.get("sha256_of_rows"):
            fails.append(f"{tag} log rows do not match the sha256 in the result file")
    if permanent and "gapperm" not in (meta.get("log_files") or {}):
        fails.append("a permanent-shift (P) gap view without its gapperm charges file")
    if all(t in lines for t in ("events", "days", "costs")):
        combined = ft.combined_sha256(lines["events"], lines["days"], lines["costs"])
        job.log_sha256 = combined
        if combined != meta.get("log_sha256"):
            fails.append("the combined log_sha256 of the three decision-log files differs from the result file")
    if "events" not in lines or "costs" not in lines or "trades" not in lines or "equity" not in lines or fails:
        events_ok = "events" in lines
        if events_ok:
            try:
                job.g9 = g9_of_event_rows(ev._parse(lines["events"], ev._event_types(ft.EVENT_STRATEGY), "events"))
            except (mx.LogError, ValueError) as exc:
                fails.append(f"events: {exc}")
        return job
    try:
        events = ev._parse(lines["events"], ev._event_types(ft.EVENT_STRATEGY), "events")
        cost_rows = ev._parse(lines["costs"], [int, int, int, int, float, float], "costs")
        job.g9 = g9_of_event_rows(events)
        digits, start = int(meta["digits"]), float(meta["start_balance"])
        trades = mx.trades_from_log(ft.EVENT_STRATEGY, events, cost_rows, digits, mx.CONTRACT_SIZE[symbol])
        job.trade_count = len(trades)
        if ft.rows_sha256(ft.rows(ft.trade_rows(trades))) != ft.rows_sha256(lines["trades"]):
            fails.append("the trade list in the result differs from the trades recomputed from events and costs")
        extra_commission: dict[int, float] = {}
        if permanent:
            for line in lines.get("gapperm", []):
                c = line.split(",")
                if len(c) != len(ft.GAPPERM_COLUMNS):
                    raise mx.LogError(f"gapperm row with {len(c)} columns: {line}")
                extra_commission[int(c[0])] = extra_commission.get(int(c[0]), 0.0) + float(c[5])
            if (meta.get("gap_permanent") or {}).get("charges") != len(lines.get("gapperm", [])):
                fails.append("gap_permanent.charges differs from the rows of the gapperm file")
        _sc, make_costs = ft.scenario_of(view.cost, view.swap, symbol, _w1_of(ctx, meta, symbol, fails))
        rec = ft.reconcile_family(trades, make_costs(int(meta["first_ms"]), int(meta["last_ms"])), extra_commission=extra_commission,
                                  model_tolerance=MODEL_TOLERANCE)
        _check_inertness(meta, cost_rows, fails)
        if view.gap != "GH" and "extra_loss_vs_gh" not in meta:
            fails.append("a gap view of a full run without extra_loss_vs_gh")
        ends, day_keys, bids, asks, stored = _equity_parse(lines["equity"])
        eq = mx.daily_equity(trades, start, ends, bids, asks, mx.CONTRACT_SIZE[symbol] * 0.01 / 10**digits)
        tol = equity_tolerance(len(trades))
        if len(eq) != len(stored) or any(abs(x - y) > tol for x, y in zip(eq, stored, strict=True)):
            fails.append("the stored daily equity differs from the equity recomputed from trades and day-end quotes")
        if ends and ends[0] < ctx.trade_from_ms:
            fails.append("the equity file holds a day before the first trading month")
        run = mx.LoadedRun(meta=dict(meta), trades=trades, reconciliation=rec, balance=mx.balance_curve(trades, start),
                           day_end_ms=ends, daily_equity=eq, metrics=mx.metrics(trades, eq, start))
    except Exception as exc:
        fails.append(f"{type(exc).__name__}: {exc}")
        return job
    job.metrics = run.metrics
    job.reconciliation = {"ok": rec.ok, "n_trades": rec.n_trades, "max_abs_residual": rec.max_abs_residual,
                          "max_model_residual": rec.max_model_residual, "model_mismatches": rec.model_mismatches}
    if not rec.ok:
        fails.append(f"reconciliation failed: residual {rec.max_abs_residual:.3g}, model residual {rec.max_model_residual}, "
                     f"{rec.model_mismatches} model mismatches")
    nets = [t.net_usd for t in trades]
    job.max_loss_fraction = ev.largest_loss_fraction(nets, start)
    if view == ctx.accept:
        job.net_usd = np.asarray(nets, dtype=np.float64)
        job.day_keys = day_keys
        job.daily_returns = ev.daily_returns(eq, start)
    return job


# ---------------------------------------------------------------------------------------------------------------------
# the result set


@dataclass
class ResultSetV2:
    registry: RegistryV3
    params: ParamsV2
    views: dict[str, ev.View]
    trade_from: str
    jobs: dict[str, JobResultV2]
    by_trial: dict[str, dict[ev.View, JobResultV2]]
    stray: list[str]
    missing: dict[str, list[str]]
    consistency: dict[str, Any] = field(default_factory=dict)

    @property
    def accept(self) -> ev.View:
        return self.views["acceptance"]

    def trial_views(self, trial_id: str) -> ev.TrialViews:
        tv = self.by_trial[trial_id]
        return ev.TrialViews(tv.get(self.views["acceptance"]), tv.get(self.views["ss06b"]), tv.get(self.views["p2"]), tv.get(self.views["p3"]))


def load_result_set(root: Path, registry_path: Path, params: ParamsV2 | None = None) -> ResultSetV2:
    """Read every ``root/res/*.json``. ``IncompleteResultSet`` when a required job is missing and ``allow_incomplete`` is False."""
    params = params or ParamsV2()
    reg = load_registry_v3(registry_path)
    resolve_n_trials(params, reg)  # refuses a bad N before any result file is read
    lo, hi = ev.window_bounds(reg.windows, params.expect_window)
    trade_from = params.trade_from or lo
    views = views_v2(params)
    res_dir = root / "res"
    missing = {t: [ev.job_name(t, v) for v in views.values() if not (res_dir / f"{ev.job_name(t, v)}.json").exists()] for t in reg.ids()}
    all_missing = sorted(n for names in missing.values() for n in names)
    if all_missing and not params.allow_incomplete:
        raise ev.IncompleteResultSet(all_missing)
    ctx = _Ctx(root, reg, params, ev.month_start_ms(trade_from), trade_from, hi, views["acceptance"])
    jobs: dict[str, JobResultV2] = {}
    by_trial: dict[str, dict[ev.View, JobResultV2]] = {t: {} for t in reg.ids()}
    stray: list[str] = []
    for path in sorted(res_dir.glob("*.json")) if res_dir.is_dir() else []:
        job = load_job_v2(ctx, path)
        jobs[job.name] = job
        if job.trial in by_trial and job.view is not None and job.name == ev.job_name(job.trial, job.view):
            by_trial[job.trial][job.view] = job
        else:
            stray.append(job.name)
    consistency = check_wave_consistency(jobs, params)
    return ResultSetV2(reg, params, views, trade_from, jobs, by_trial, sorted(stray), missing, consistency)


# ---------------------------------------------------------------------------------------------------------------------
# the whole evaluation


def default_code_files() -> dict[str, Path]:
    pkg = Path(__file__).resolve().parent
    names = ("metrics.py", "selection_stats.py", "report_guard.py", "costs.py", "evaluation.py", "evaluation_v2.py", "family_trials.py",
             "f1_reference.py", "f2_reference.py", "f3_reference.py", "f4_reference.py", "f1_windows.py", "f2_windows.py",
             "data_policy.py", "gap_stress.py", "w1_swap.py", "w1_calibration.py", "run_lock.py", "run_provenance.py", "mt5_ticks.py")
    files = {f"vektorix/backtest/{n}": pkg / n for n in names}
    for script in ("is_evaluate_v2.py", "family_trial_run.py", "calibrate_w1.py", "make_family_manifest.py"):
        p = pkg.parents[1] / "scripts" / script
        if p.exists():
            files[f"scripts/{script}"] = p
    return files


def evaluate(root: Path, registry_path: Path, params: ParamsV2 | None = None, code_files: Mapping[str, Path] | None = None) -> dict[str, Any]:
    return evaluate_set(load_result_set(root, registry_path, params), code_files)


def _summary(job: JobResultV2 | None) -> dict[str, Any] | None:
    return ev._summary(job)


def evaluate_set(rs: ResultSetV2, code_files: Mapping[str, Path] | None = None) -> dict[str, Any]:
    params, reg, accept = rs.params, rs.registry, rs.accept
    ids = reg.ids()
    all_missing = sorted(n for names in rs.missing.values() for n in names)
    families = reg.families()
    trials_out: dict[str, Any] = {}
    for tr in reg.trials:
        tid = tr["id"]
        tview = rs.trial_views(tid)
        family = {m: rs.by_trial[m].get(accept) for m in families[(tr["strategy"], tr["instrument"])]}
        gates = ev.evaluate_trial_gates(tid, tview, family, params, rs.missing[tid])
        g = gates["gates"]
        if g["G3"]["note"].startswith("no usable P0 x SS06B"):  # evaluation.py (frozen) names the first-wave view
            g["G3"]["note"] = f"no usable result in the G3 view ({rs.views['ss06b'].label()})"
        g["G9"] = gate_g9({"acceptance": tview.acceptance, "ss06b": tview.ss06b, "p2": tview.p2}, params.g9_scope)
        first = next((x for x in GATES_V2 if not g[x]["passed"]), None)
        gates["first_failed"], gates["all_gates_passed"] = first, first is None
        trials_out[tid] = {"strategy": tr["strategy"], "instrument": tr["instrument"], "family": [tr["strategy"], tr["instrument"]],
                           "variant": tr["variant"], "inertness": (tview.acceptance.extra.get("inertness") if tview.acceptance else None),
                           "extra_loss_vs_gh": (tview.acceptance.extra.get("extra_loss_vs_gh") if tview.acceptance else None), "summary": _summary(tview.acceptance if tview.acceptance and tview.acceptance.usable else None),
                           "jobs": {k: (None if j is None else j.name) for k, j in
                                    zip(("acceptance", "ss06b", "p2"), (tview.acceptance, tview.ss06b, tview.p2), strict=True)},
                           **gates}

    series: dict[str, tuple[Sequence[int], Sequence[float]]] = {}
    substituted: list[str] = []
    for tid in ids:
        acc = rs.trial_views(tid).acceptance
        if acc is not None and acc.usable:
            series[tid] = (acc.day_keys, acc.daily_returns)
        else:
            substituted.append(tid)
    days, matrix = ev.daily_matrix(ids, series)
    n_trials = resolve_n_trials(params, reg)
    wave: dict[str, Any] = ev.wave_controls(matrix, ids, n_trials, params.n_boot, params.seed_salt)
    zero_cols = [t for j, t in enumerate(ids) if t not in substituted and not matrix[:, j].any()]
    wave["matrix"] = {"first_day": days[0] if days else None, "last_day": days[-1] if days else None,
                      "substituted_zero_columns": sorted(substituted), "all_zero_columns": zero_cols,
                      "note": "columns of trials without a usable acceptance result are all zero"}
    candidates = [t for t in ids if trials_out[t]["all_gates_passed"]]
    final = ev.finalists(candidates, wave)
    for tid in ids:
        entry = trials_out[tid]
        entry["candidate"], entry["finalist"] = tid in candidates, tid in final
        reasons: list[str] = []
        if tid in candidates and tid not in final:
            if not wave["spa"]["pass"]:
                reasons.append("SPA")
            if not wave["pbo"]["pass"]:
                reasons.append("PBO")
            if not wave["dsr"][tid]["pass"]:
                reasons.append("DSR")
        entry["wave_failures"] = reasons
        ff = entry["first_failed"]
        entry["label"] = GATE_LABEL_V2[ff] if ff is not None else ("FINALIST" if tid in final else "NOT PROVEN")
        entry["label_class"] = ev.LABEL_CLASS.get(entry["label"], entry["label"])
    wave["finalists"], wave["candidates"] = final, candidates
    wave["dsr_n_note"] = (f"N = {n_trials} (registry dsr_n_total = {reg.dsr_n_total}); the variance of the Sharpe ratios comes from the {len(ids)} "
                          f"columns of this wave only ({len(zero_cols)} all-zero column(s) lower it); the first wave's Sharpe ratios are not included")
    wave["consistency"] = rs.consistency

    code = {k: ev.file_sha256(p) for k, p in sorted((code_files or default_code_files()).items())}
    jobs_out: dict[str, Any] = {}
    for name in sorted(rs.jobs):
        j = rs.jobs[name]
        jobs_out[name] = {"trial": j.trial, "view": None if j.view is None else {"engine": j.view.engine, "cost": j.view.cost, "swap": j.view.swap,
                                                                                    "policy": j.view.policy, "gap": getattr(j.view, "gap", "GH")},
                          "usable": j.usable, "failures": j.failures, "metrics": j.metrics, "reconciliation": j.reconciliation,
                          "max_single_loss_fraction": j.max_loss_fraction, "g9": j.g9, "n_trades": j.trade_count,
                          "log_sha256": j.log_sha256, "files_sha256": j.files, "provenance": j.extra}
    return ev._sanitize({
        "schema": SCHEMA, "incomplete": bool(all_missing), "missing_required_jobs": all_missing,
        "parameters": {"n_boot": params.n_boot, "seed_salt": params.seed_salt, "expect_window": params.expect_window, "engine": params.engine,
                       "start_balance": params.start_balance, "trade_from": rs.trade_from, "n_trials_dsr": n_trials, "n_trials_registry": reg.dsr_n_total,
                       "require_final_m": params.require_final_m, "pinned": dict(params.expect),
                       "allow_incomplete": params.allow_incomplete, "g9_scope": params.g9_scope,
                       "views": {"accept_cost": params.accept_cost, "accept_swap": params.accept_swap, "accept_gap": params.accept_gap,
                                 "g3_cost": params.g3_cost, "rates_sha256": ev.file_sha256(Path(params.rates_path)) if params.rates_path else None},
                       "required_views": {k: v.label() for k, v in rs.views.items()},
                       "cost_view_note": _view_note(params)},
        "thresholds": {"G1_min_trades": ev.MIN_TRADES, "G2_min_pf": ev.MIN_PF, "G4_max_equity_dd_pct": ev.MAX_EQUITY_DD_PCT,
                       "G5_level": ev.CI_LEVEL, "G6_pf_tolerance": rg.PF_TOLERANCE, "G7_min_median_pf": ev.G7_MIN_MEDIAN_PF,
                       "G8_dd95_max": ev.MC_MAX_DD95, "G8_p_ruin_below": ev.MC_MAX_P_RUIN, "G9_max_share": "2/100",
                       "spa_alpha": ev.SPA_ALPHA, "pbo_max": ev.PBO_MAX, "dsr_min": ev.DSR_MIN},
        "registry_sha256": reg.sha256, "code_sha256": code, "trial_ids": ids, "trials": trials_out, "wave": wave, "jobs": jobs_out,
        "stray_result_files": rs.stray,
    })


def _view_note(p: ParamsV2) -> str:
    if (p.accept_cost, p.accept_swap, p.accept_gap) == VIEW_PRESETS["s2_w1_g90"][:3]:
        return "S2 (SS06A) + W1 + G90: pre-registered Cost Model v2 view; W1 is a model, not a historical swap"
    return f"DIAGNOSTIC view {p.accept_cost} + {p.accept_swap} + {p.accept_gap}, not the pre-registered S2 + W1 + G90"


def canonical_json(result: Mapping[str, Any]) -> str:
    return ev.canonical_json(result)


# ---------------------------------------------------------------------------------------------------------------------
# markdown


def _sensitivity_section(res: Mapping[str, Any]) -> list[str]:
    """Report-only tables (D-089 condition 1: S2 is never shown alone; COST_MODEL section 2: next to W1 always W0 and W2)."""
    jobs, ids, p = res["jobs"], res["trial_ids"], res["parameters"]
    gap = p["views"]["accept_gap"]
    out = ["## 5a. FACT: sezgirlik (FAQAT HISOBOT, darvozaga kirmaydi): S0 / S1 / S2 x W0 / W1 / W2", "",
           f"Gap ko'rinishi: {gap}, siyosat P0. S0 = V2S0 (slippage 0), S1 = V2S1 (0.5 x spread), S2 = SS06A (qabul xarajati). "
           "W0 = SWAP0, W1 = foiz-farqi modeli, W2 = SWAPCUR (nominal). S2 hech qachon yolg'iz ko'rsatilmaydi.", ""]
    combos = [(c, w) for c in SENSITIVITY_COSTS for w in SENSITIVITY_SWAPS]

    def name(t: str, cost: str, swap: str, g: str) -> str:
        return ev.job_name(t, ViewG(p["engine"], cost, swap, "P0", False, g))

    present = {t: sum(1 for c, w in combos if name(t, c, w, gap) in jobs) for t in ids}
    missing = [t for t in ids if present[t] < len(combos)]
    if missing:
        out += [f"OGOHLANTIRISH: {len(missing)} trialda sezgirlik ishlari to'liq emas ({len(combos)} ta kerak); S2 yolg'iz ko'rsatilmasligi sharti "
                "(D-089 sharti 1) bajarilmagan. Misol: " + ", ".join(f"{t} ({present[t]}/{len(combos)})" for t in missing[:3]), ""]
    head = ["trial", *[f"{c}/{w}" for c, w in combos]]
    for title, key, nd in (("PF", "profit_factor", 2), ("kutilgan USD", "expectancy_usd", 2)):
        rows = []
        for t in ids:
            cells = []
            for c, w in combos:
                j = jobs.get(name(t, c, w, gap))
                cells.append("-" if j is None or j["metrics"] is None else ev._n(j["metrics"][key], nd))
            rows.append([t, *cells])
        out += [f"### {title}", "", *ev._table(head, rows)]
    out += ["### Gap ko'rinishlari (qabul xarajati va swapi bilan)", ""]
    rows = []
    for t in ids:
        cells = []
        for g in SENSITIVITY_GAPS:
            j = jobs.get(name(t, p["views"]["accept_cost"], p["views"]["accept_swap"], g))
            cells.append("-" if j is None or j["metrics"] is None else f"{ev._n(j['metrics']['profit_factor'])} / {ev._n(j['metrics']['expectancy_usd'])}")
        rows.append([t, *cells])
    out += ev._table(["trial (PF / exp USD)", *SENSITIVITY_GAPS], rows)
    return out


def render_markdown(res: Mapping[str, Any]) -> str:
    """Report tables. Every registered trial is listed, rejected ones included; numbers are FACT, labels INFERENCE-free."""
    trials, jobs, wave = res["trials"], res["jobs"], res["wave"]
    ids: list[str] = res["trial_ids"]
    p = res["parameters"]
    out: list[str] = []
    if res["incomplete"]:
        out += [f"INCOMPLETE: {len(res['missing_required_jobs'])} jobs required for the acceptance view are missing; "
                "the numbers below are not an acceptance result.", ""]
    out += ["# IS 2-to'lqin baholash hisoboti (F1..F4)", "", f"Sxema: `{res['schema']}` · reyestr SHA-256: `{res['registry_sha256']}`", "",
            f"Trial soni: {len(ids)} · DSR N = {p['n_trials_dsr']} · G9 doirasi: {p['g9_scope']}" + (" (DIAGNOSTIKA, prereg uchun emas)" if p["g9_scope"] != "gate_views" else ""), ""]
    rv = p["required_views"]
    out += ["## 1. FACT: qabul ko'rinishi", "", f"Ko'rinish: {rv['acceptance']} ({p['cost_view_note']})", "",
            f"- G3 = {rv['ss06b']} (P0): xarajat ko'rinishi SS06B (komissiya 7 USD/lot), W1 va G90 bilan (D-114 D-4);",
            f"- G6 = {rv['p2']} (qattiq siyosat P2), P3 veto = {rv['p3']}: ikkalasi ham qabul ko'rinishining o'zi (S2 + W1 + G90);",
            f"- DSR: {wave['dsr_n_note']}.", ""]
    head = ["trial", "savdolar", "PF", "exp USD", "exp R", "win rate", "Sharpe", "Sortino", "equity DD %", "balans DD %", *GATES_V2, "belgi"]
    rows = []
    for t in ids:
        e = trials[t]
        s = e["summary"] or {}
        rows.append([t, ev._n(s.get("n_trades"), 0), ev._n(s.get("profit_factor")), ev._n(s.get("expectancy_usd")), ev._n(s.get("expectancy_r"), 3),
                     ev._pct(s.get("win_rate"), 1), ev._n(s.get("sharpe")), ev._n(s.get("sortino")), ev._n(s.get("max_equity_dd_pct")),
                     ev._n(s.get("max_balance_dd_pct")), *["OK" if e["gates"][g]["passed"] else "FAIL" for g in GATES_V2], e["label"]])
    out += ev._table(head, rows)
    out += ["## 2. FACT: G9 (DATA_DEFECT / ENTRY, har ish alohida)", ""]
    rows = []
    for name in sorted(jobs):
        g9 = jobs[name]["g9"]
        if g9 is not None:
            rows.append([name, str(g9["entries"]), str(g9["data_defect_exits"]), g9["share_text"], ("UNEXPLAINED" if g9["unexplained"] else "OK") + (" (P3: faqat ma'lumot, G9 ga kirmaydi)" if name.endswith(".P3") else "")])
    out += ev._table(["ish", "ENTRY", "DATA_DEFECT chiqishlar", "ulush", "G9"], rows)
    out += ["## 3. FACT: darvoza qiymatlari", ""]
    rows = []
    for t in ids:
        g = trials[t]["gates"]
        g5, g6, g7, g8 = g["G5"]["value"], g["G6"]["value"], g["G7"]["value"], g["G8"]["value"]
        rows.append([t, ev._n(g["G1"]["value"], 0), ev._n(g["G2"]["value"]), ev._n(g["G3"]["value"]), ev._n(g["G4"]["value"]),
                     ev._n(g5["lower"]) if g5 else "-", ev._n(g6["pf_difference_p0_p2"]) if g6 else "-",
                     ("veto" if g6["p3_veto"] else "yo'q") if g6 else "-", ev._n(g7["median_pf"]) if g7 else "-", ev._pct(g8["dd95"]) if g8 else "-", ev._pct(g8["p_ruin"]) if g8 else "-",
                     g["G9"]["note"]])
    out += ev._table(["trial", "G1 savdolar", "G2 PF", "G3 exp", "G4 DD %", "G5 quyi chegara", "G6 |dPF|", "G6 P3 veto", "G7 PF mediana",
                      "G8 DD95", "G8 P(DD>=50%)", "G9"], rows)
    out += ["## 3a. FACT: inertlik hisoblagichlari (qabul ko'rinishi; W1 va G-stress amalda ta'sir qildimi)", ""]
    rows = []
    for t in ids:
        i = trials[t].get("inertness") or {}
        x = trials[t].get("extra_loss_vs_gh") or {}
        rows.append([t, ev._n(i.get("trades_total"), 0), ev._n(i.get("trades_across_rollover"), 0), ev._n(i.get("w1_swap_sum_usd")),
                     ev._n(i.get("ticks_shifted"), 0), ev._n(i.get("positions_across_closure"), 0), ev._n(i.get("positions_with_s_gt_0"), 0),
                     ev._n(i.get("stopped_out_by_stress"), 0), ev._n(i.get("gap_open_entries_blocked"), 0), ev._n(x.get("usd"))])
    out += ev._table(["trial", "savdolar", "rollover kesganlar", "W1 swap yig'indisi USD", "surilgan tick", "yopilishni ochiq o'tkazgan",
                      "s > 0", "stress tufayli stopdan", "bloklangan kirish", "G-H ga nisbatan qo'shimcha zarar USD"], rows)
    out += ["## 4. To'lqin darajasidagi nazoratlar", ""]
    spa, pbo, dsr = wave["spa"], wave["pbo"], wave["dsr"]
    out.append(f"Matritsa: {wave.get('rows')} kun x {wave.get('columns')} trial; nol ustunlar: {wave['matrix']['all_zero_columns']}; "
               f"almashtirilgan ustunlar: {wave['matrix']['substituted_zero_columns']}")
    out.append("")
    if spa["computed"]:
        out += ev._table(["SPA", "qiymat"], [["p consistent (qaror)", ev._n(spa["p_consistent"], 4)], ["p lower", ev._n(spa["p_lower"], 4)],
                                            ["p upper", ev._n(spa["p_upper"], 4)], ["eng yaxshi trial", spa["best_trial"]],
                                            ["natija", "OK" if spa["pass"] else "FAIL"]])
    else:
        out += [f"SPA hisoblanmadi: {spa.get('reason')}", ""]
    if pbo["computed"]:
        out += ev._table(["PBO", "qiymat"], [["PBO", ev._n(pbo["pbo"], 4)], ["bo'linishlar", str(pbo["n_splits"])],
                                            ["natija", "OK" if pbo["pass"] else "FAIL"]])
    else:
        out += [f"PBO hisoblanmadi: {pbo.get('reason')}", ""]
    rows = [[t, ev._n(dsr[t].get("dsr"), 4), "OK" if dsr[t]["pass"] else "FAIL", "ha" if trials[t]["candidate"] else "yo'q",
             "ha" if trials[t]["finalist"] else "yo'q", ",".join(trials[t]["wave_failures"]) or "-"] for t in ids]
    out += ev._table(["trial", "DSR", "DSR > 0.95", "nomzod (G0-G9)", "finalist", "to'lqin rad etishi"], rows)
    out += [f"Finalistlar: {wave['finalists']}", ""]
    out += ["## 5. FACT: barcha ishlar (xarajat va siyosat ko'rinishlari)", ""]
    rows = [[n, *ev._job_cells(jobs, n)] for n in sorted(jobs)]
    out += ev._table(["ish", "savdolar", "PF", "exp USD", "Sharpe", "equity DD %", "eng katta zarar / balans"], rows)
    out += _sensitivity_section(res)
    out += ["## 6. Cheklovlar", "",
            "- Tick manbasi `unverified_source`.",
            f"- Ko'rinishlar: qabul {p['required_views']['acceptance']}, G3 {p['required_views']['ss06b']}, G6 {p['required_views']['p2']}, "
            f"P3 {p['required_views']['p3']}. {p['cost_view_note']}.",
            "- W1 swapi ssenariy (foiz-farqi modeli, ustama m 2026 kalibrlashidan); u 2017-2021 tarixiy swapni isbotlamaydi.",
            "- G90 - bir tick'lik gap surishi (ikki marta hisoblamaydi); G99/GMAX tarixiy kvantil/maksimum, ehtimollik kafolati emas.",
            "- P3 faqat veto (NON_CAUSAL, dublikatsiz ko'rinish, faqat qabul ko'rinishida): G6 da DATA-SENSITIVE qila oladi, hech qachon qutqarmaydi va G9 ga kirmaydi.",
            "- Maksimal equity pasayishi kun oxiri (NY 17:00) namunalari bo'yicha: haqiqiy pasayishning quyi chegarasi.",
            "- G9 ulushi har ish ichida alohida sanaladi (D-103); aralashtirilmaydi.", ""]
    out += ["## 7. Yaxlitlik (G0) xatolari", ""]
    bad = [(n, j["failures"]) for n, j in sorted(jobs.items()) if j["failures"]]
    out += [f"- `{n}`: " + " | ".join(f) for n, f in bad] if bad else ["Hech bir ishda xato yo'q."]
    if res["missing_required_jobs"]:
        out += ["", f"Yo'q ishlar ({len(res['missing_required_jobs'])}): " + ", ".join(f"`{m}`" for m in res["missing_required_jobs"])]
    cons = wave.get("consistency") or {}
    out += ["", "## 7a. To'lqin ichida bir xil dalil (H-1)", "", f"Tekshirilgan ishlar: {cons.get('jobs_checked')}; og'ishlar: {len(cons.get('deviations') or [])}", ""]
    out += ev._table(["maydon", "to'lqin qiymati"], [[k, f"`{str(v)[:64]}`"] for k, v in (cons.get("reference") or {}).items()])
    out += ["", "## 8. Kod SHA-256", ""]
    out += ev._table(["fayl", "SHA-256"], [[k, f"`{v}`"] for k, v in res["code_sha256"].items()])
    return "\n".join(out) + "\n"

