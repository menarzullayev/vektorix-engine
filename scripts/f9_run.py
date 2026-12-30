"""Run the three F9 trials and write the report. REFUSES to start unless the frozen specification is audited and unchanged.

    PYTHONPATH=. python scripts/f9_run.py --curated DIR --out-dir OUT

``docs/research/f9/FREEZE.json`` holds the sha256 of every file the result depends on and the auditor's approval of one commit;
the files must be the same in the record, in that commit and in the working tree (see ``refusal``).
Decision: view (b), one continuous account per trial and deposit, ``walk_forward.demo_gate``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from vektorix.backtest import f6_report as rpt
from vektorix.backtest import f6_runner as f6
from vektorix.backtest import f9_runner as run
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.risk_guard import ny17_day

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs/research/f9"
FROZEN = (
    "docs/research/f9/PREREG_V4_F9_SPEC.md",
    "docs/research/f9/TRIAL_REGISTRY_v4_F9.json",
    "docs/research/f9/events_2016_2026.csv",
    "scripts/f9_run.py",
    *(
        f"vektorix/backtest/{m}.py"
        for m in ("f9_events", "f9_runner", "f6_data", "f6_replay", "f6_report", "f6_runner", "f6_seasonality",
                  "f6_signals", "f6_sizing", "f6_walkforward", "costs", "data_policy", "f1_reference", "f2_reference",
                  "gap_stress", "mt5_ticks", "risk_guard", "selection_stats", "tick_bars", "trials", "w1_swap",
                  "walk_forward")
    ),
)  # fmt: skip


def digest(data: bytes) -> str:
    """sha256 with LF line ends, so that a Windows and a Linux checkout agree."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def at_commit(repo: Path, commit: str, name: str) -> bytes | None:
    r = subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{name}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def refusal(freeze: Path, repo: Path = REPO) -> str:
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
    return ""


def report_block(tid: str, r: wf.WalkForwardResult, cap: float, journal: Path) -> dict[str, Any]:
    spec = run.SPECS[run.TRIALS[tid]]
    halves = [wf.Block(f"{a}..{b}", a, b) for a, b in f6._chunks(*run.WINDOW)]
    return {
        "table": rpt.table(r, cap, spec.contract_size, spec.digits),
        "dsr": r.dsr,
        "net_cost_x1.25": r.by_cost[1.25].net_usd,
        "max_dd_closed_pct": 100.0 * f6.closed_dd(r, cap),
        "gate": wf.demo_gate(r),
        "by_half_year": [
            {"label": q.label, "trades": q.trades, "net_usd": q.net_usd, "pf": q.profit_factor}
            for q in wf.by_period(r.base, halves, day_of=ny17_day)
        ],
        "journal": journal.name,
        "journal_rows": rpt.write_journal(journal, r),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--curated", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    a = ap.parse_args(argv)
    why = refusal(DOCS / "FREEZE.json")
    if why:
        print(f"REFUSED: {why}", file=sys.stderr)
        return 2
    a.out_dir.mkdir(parents=True, exist_ok=True)
    runs: dict[str, Any] = {}
    signals: dict[str, Any] = {}
    # one symbol at a time: its quotes are read once and serve every deposit and view
    results: dict[tuple[float, str], dict[str, wf.WalkForwardResult]] = {}
    for n, (tid, symbol) in enumerate(run.TRIALS.items(), 1):
        for cap in (50.0, 100.0):
            for view in ("a", "b"):
                cfg = run.RunConfig(a.curated, DOCS / "events_2016_2026.csv", symbol, cap, view)
                results.setdefault((cap, view), {})[tid] = run.evaluate(cfg)
        signals[tid] = run.signal_counts(cfg)
        print(f"Progress: {n}/{len(run.TRIALS)} {tid}", flush=True)
    for (cap, view), res in results.items():
        final, sharpes = f6.finalize(res)
        runs[f"{cap:g}-{view}"] = {
            "trial_sharpes": sharpes,
            "trials": {
                t: report_block(t, r, cap, a.out_dir / f"journal-{t}-{cap:g}-{view}.jsonl")
                for t, r in final.items()
            },
        }
    out = {"n_trials": run.N_TRIALS, "n_sharpes": run.N_SHARPES, "gate": wf.GATE, "decision_view": "b",
           "signals": signals, "runs": runs}  # fmt: skip
    (a.out_dir / "report.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
