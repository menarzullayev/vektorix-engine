"""Run the four F10 trials and write the report. REFUSES to start unless the frozen specification is audited and unchanged.

    PYTHONPATH=. python scripts/f10_run.py --curated DIR --macro DIR --catalog gaps_catalog_v3_1.json --rates policy_rates.csv \
        --w1-m-file w1_m_final.json --out-dir OUT [--counts]

``--counts`` only counts the signals and the entries that fit the account at the start (no price after an entry is read) and is always
allowed. ``docs/research/f10/FREEZE.json`` holds the sha256 of every file the result depends on and the auditor's approval of one
commit; the files must be the same in the record, in that commit and in the working tree (see ``refusal``). Decision: view (b), one continuous account per trial and deposit, ``walk_forward.demo_gate``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest import f6_report as rpt
from vektorix.backtest import f6_runner as f6
from vektorix.backtest import f10_runner as run
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.risk_guard import ny17_day

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs/research/f10"
INPUTS = "docs/research/f10/F10_INPUTS.json"  # sha256 of the yield, gap, rate and swap files
FROZEN = (
    "docs/research/f10/PREREG_V4_F10_SPEC.md",
    "docs/research/f10/TRIAL_REGISTRY_v4_F10.json",
    INPUTS,
    "scripts/f10_run.py",
    "vektorix/adapters/market_data/exness_ingest.py",
    *(
        f"vektorix/backtest/{m}.py"
        for m in ("f10_runner", "f10_signals", "f6_data", "f6_replay", "f6_report", "f6_runner", "f6_seasonality", "f6_signals",
                  "f6_walkforward", "costs", "data_policy", "f1_reference", "f2_reference", "gap_stress", "mt5_ticks", "risk_guard",
                  "selection_stats", "tick_bars", "trials", "w1_swap", "walk_forward")
    ),
)  # fmt: skip


def digest(data: bytes) -> str:
    """sha256 with LF line ends, so that a Windows and a Linux checkout agree."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def at_commit(repo: Path, commit: str, name: str) -> bytes | None:
    r = subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{name}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def refusal(freeze: Path, given: dict[str, str], repo: Path = REPO) -> str:
    """Why the run is not allowed; empty when it is. Anything but the exact approval below is a refusal:
    ``"audit": {"decision": "APPROVED", "commit": "<full sha of the commit the auditor read>"}``."""
    if not freeze.exists():
        return f"no {freeze.name}: the specification is not frozen"
    try:
        f = json.loads(freeze.read_text(encoding="utf-8"))
        audit, files = f["audit"], f["files"]
    except (ValueError, KeyError, TypeError):
        return f"{freeze.name} is not a freeze record"
    if not isinstance(audit, dict) or set(audit) != {"decision", "commit"}:
        return "the audit record must hold exactly 'decision' and 'commit'"
    commit = audit["commit"]
    if audit["decision"] != "APPROVED":
        return "the auditor has not approved: decision must be exactly 'APPROVED'"
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        return "the audit record needs the full 40-digit sha of the approved commit"
    if not isinstance(files, dict) or set(files) != set(FROZEN):
        return "the freeze record does not list exactly the frozen files"
    for name in FROZEN:
        approved = at_commit(repo, commit, name)
        if approved is None:
            return f"{name} is not in commit {commit}"
        if not files[name] == digest(approved) == digest((repo / name).read_bytes()):
            return f"{name} differs from the approved commit"
    want = json.loads((repo / INPUTS).read_text(encoding="utf-8"))
    wrong = sorted(n for n in want.keys() | given.keys() if want.get(n) != given.get(n))
    return f"input files differ from {INPUTS}: {wrong}" if wrong else ""


def inputs(a: argparse.Namespace) -> dict[str, str]:
    files = [*sorted((a.macro / "treasury_real").glob("real_yield_*.csv")), a.catalog, a.rates, a.w1_m_file]
    return {f.name: digest(f.read_bytes()) for f in files}


def registry() -> dict[str, Any]:
    return {
        "registry_version": "4-F10-fragment",
        "status": "DRAFT",
        "window": list(run.WINDOW),
        "dsr_n": f6.N_TRIALS,
        "n_sharpes": len(run.TRIALS),
        "gate": wf.GATE,
        "trials": [
            {"id": t, "instrument": run.SYMBOL, "dollar_must_agree": usd, "stop_atr20": k, "status": "DRAFT", "runs": []}
            for t, (usd, k) in run.TRIALS.items()
        ],
    }


def counts(weeks: list[run.Plan]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    a, b = wf.span_ms(*run.WINDOW)
    for t, (usd, _) in run.TRIALS.items():
        mine = [p for p in weeks if a <= p.entry_ms < b and (p.usd_agrees or not usd)]
        years = 1970 + np.array([p.day for p in mine]).astype("datetime64[D]").astype("datetime64[Y]").astype(int)
        out[t] = {
            "long": sum(p.side > 0 for p in mine),
            "short": sum(p.side < 0 for p in mine),
            "by_year": {int(y): int(n) for y, n in zip(*np.unique(years, return_counts=True), strict=True)},
            **{f"${c}": run.replay_counts(weeks, c, t) for c in (50, 100)},
        }
    return out


def _one(job: tuple[f6.RunConfig, list[run.Plan], str]) -> wf.WalkForwardResult:
    return run.evaluate(*job)


def block(tid: str, r: wf.WalkForwardResult, cap: float, journal: Path) -> dict[str, Any]:
    halves = [wf.Block(f"{a}..{b}", a, b) for a, b in f6._chunks(*run.WINDOW)]
    sides = {n: [t["net_usd"] for t in r.base.trades if t["side"] == s] for n, s in (("long", 1), ("short", -1))}
    return {
        "table": rpt.table(r, cap, run.SPEC.contract_size, run.SPEC.digits),
        "dsr": r.dsr,
        "net_cost_x1.25": r.by_cost[1.25].net_usd,
        "max_dd_closed_pct": 100.0 * f6.closed_dd(r, cap),
        "gate": wf.demo_gate(r),
        "by_side": {n: {"trades": len(v), "net_usd": sum(v)} for n, v in sides.items()},
        "by_half_year": [
            {"label": q.label, "trades": q.trades, "net_usd": q.net_usd, "pf": q.profit_factor}
            for q in wf.by_period(r.base, halves, day_of=ny17_day)
        ],
        "journal": journal.name,
        "journal_rows": rpt.write_journal(journal, r),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("--curated", "--macro", "--catalog", "--rates", "--w1-m-file", "--out-dir"):
        ap.add_argument(k, required=True, type=Path)
    ap.add_argument("--counts", action="store_true")
    a = ap.parse_args(argv)
    if not a.counts and (why := refusal(DOCS / "FREEZE.json", inputs(a))):
        print(f"REFUSED: {why}", file=sys.stderr)
        return 2
    a.out_dir.mkdir(parents=True, exist_ok=True)
    weeks = run.load_plans(a.curated, a.macro)
    if a.counts:
        (a.out_dir / "F10_CENT_COUNTS.json").write_text(json.dumps(counts(weeks), indent=1), encoding="utf-8")
        return 0
    groups = [(cap, view) for cap in (50.0, 100.0) for view in ("a", "b")]
    jobs = [
        (f6.RunConfig(root=a.curated, symbol=run.SYMBOL, variant="time", capital=cap, view=view, catalog=a.catalog,
                      rates=a.rates, m_file=a.w1_m_file), weeks, t)
        for cap, view in groups for t in run.TRIALS
    ]  # fmt: skip
    t0, results = time.monotonic(), []
    with ProcessPoolExecutor(2) as ex:  # 2 workers: RAM limit of the machine
        for n, r in enumerate(ex.map(_one, jobs), 1):
            results.append(r)
            el = time.monotonic() - t0
            print(f"Progress: {n}/{len(jobs)} ({100 * n / len(jobs):.0f}%), elapsed {el:.0f}s, ETA {el / n * (len(jobs) - n):.0f}s", flush=True)
    report: dict[str, Any] = {"n_trials": f6.N_TRIALS, "gate": wf.GATE, "counts": counts(weeks), "runs": {}}
    for g, (cap, view) in enumerate(groups):
        res = dict(zip(run.TRIALS, results[g * len(run.TRIALS) : (g + 1) * len(run.TRIALS)], strict=True))
        final, sharpes = f6.finalize(res)
        report["runs"][f"{cap:g}-{view}"] = {
            "trial_sharpes": sharpes,
            "trials": {t: block(t, r, cap, a.out_dir / f"journal-{t}-{cap:g}-{view}.jsonl") for t, r in final.items()},
        }
    (a.out_dir / "report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
