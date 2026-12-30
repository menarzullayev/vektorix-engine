"""Run the 6 gold M1 trials and write the report. REFUSES to start unless the frozen specification is audited and unchanged.

    PYTHONPATH=. python scripts/gm_run.py --curated DIR --catalog gaps_catalog_v3_1.json --rates policy_rates.csv \
        --w1-m-file w1_m_final.json --out-dir OUT [--counts]

``--counts`` only counts the plans (no price after a signal is read) and is always allowed. The lock is the one of
``scripts/f10_run.py`` with ``docs/research/gm/FREEZE.json``.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import time
from pathlib import Path
from typing import Any

from vektorix.backtest import f6_report as rpt
from vektorix.backtest import f6_runner as f6
from vektorix.backtest import gm_runner as run
from vektorix.backtest import tg_runner as tg
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.risk_guard import ny17_day

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs/research/gm"
INPUTS = "docs/research/tg/TG_INPUTS.json"  # the same data files as the TG family
FROZEN = (
    "docs/research/gm/PREREG_V4_GM_SPEC.md",
    "docs/research/gm/TRIAL_REGISTRY_v4_GM.json",
    INPUTS,
    "scripts/gm_run.py",
    "scripts/f10_run.py",
    "vektorix/adapters/market_data/exness_ingest.py",
    *(
        f"vektorix/backtest/{m}.py"
        for m in ("gm_runner", "tg_runner", "tg_signals", "f6_data", "f6_replay", "f6_report", "f6_runner", "f6_seasonality",
                  "f6_signals", "f6_walkforward", "costs", "data_policy", "f1_reference", "f2_reference", "gap_stress",
                  "mt5_ticks", "risk_guard", "selection_stats", "tick_bars", "trials", "w1_swap", "walk_forward")
    ),
)  # fmt: skip


def lock() -> Any:
    """``f10_run`` with this family's frozen files: the same refusal rules."""
    spec = importlib.util.spec_from_file_location("gm_lock", REPO / "scripts/f10_run.py")
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.FROZEN, m.INPUTS = FROZEN, INPUTS
    return m


def registry() -> dict[str, Any]:
    return {
        "registry_version": "4-GM-fragment",
        "status": "DRAFT",
        "window": list(run.WINDOW),
        "dsr_n": run.N_TRIALS,
        "n_sharpes": run.N_SHARPES,
        "gate": wf.GATE,
        "trials": [
            {"id": t, "rule": n, "target_r": r, "instrument": run.SYMBOL, "timeframe_min": 1, "status": "DRAFT", "runs": []}
            for t, (n, r) in run.TRIALS.items()
        ],
    }


def progress() -> Any:
    t0, done = time.monotonic(), [0]
    months = len(run.fd.check_months(run.fd.FIRST_MONTH, run.fd.LAST_MONTH)) + len(run.fd.check_months(*run.WINDOW))

    def log(line: str) -> None:
        done[0] += 1
        el = time.monotonic() - t0
        print(f"Progress: {line} ({done[0]}/{months}, {100 * done[0] / months:.0f}%), elapsed {el:.0f}s, "
              f"ETA {el / done[0] * (months - done[0]):.0f}s", flush=True)  # fmt: skip

    return log


def counts(cfg: f6.RunConfig) -> dict[str, Any]:
    m1, _ = run.prepare(cfg, progress())
    out: dict[str, Any] = {}
    for t, (name, r) in run.TRIALS.items():
        made = run.plans(name, r, m1)
        out[t] = {}
        for view, window in (("full", run.WINDOW), ("recent", run.RECENT)):
            lo, hi = wf.span_ms(*window)
            days = {int(d) for d in m1.t[(m1.t >= lo) & (m1.t < hi)] // run.DAY_MS if (d + 3) % 7 < 5}
            n = sum(lo <= p.t < hi for p in made)
            out[t][view] = {"plans": n, "per_weekday": round(n / len(days), 2)}
    return out


def block(r: wf.WalkForwardResult, recent: wf.TrialRun, cap: float, journal: Path) -> dict[str, Any]:
    halves = [wf.Block(f"{a}..{b}", a, b) for a, b in f6._chunks(*run.WINDOW)]
    size = tg.CONTRACT[run.SYMBOL], tg.DIGITS[run.SYMBOL]
    return {
        "table": rpt.table(r, cap, *size),
        "dsr": r.dsr,
        "net_cost_x1.25": r.by_cost[1.25].net_usd,
        "max_dd_closed_pct": 100.0 * f6.closed_dd(r, cap),
        "gate": wf.demo_gate(r),
        "by_half_year": [
            {"label": q.label, "trades": q.trades, "net_usd": q.net_usd, "pf": q.profit_factor}
            for q in wf.by_period(r.base, halves, day_of=ny17_day)
        ],
        # report only, not part of the gate: a fresh account started at RECENT
        "recent": {
            "window": list(run.RECENT),
            "trades": len(recent.trades),
            "net_usd": sum(t.net_usd for t in recent.trades),
        },
        "journal": journal.name,
        "journal_rows": rpt.write_journal(journal, r),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("--curated", "--catalog", "--rates", "--w1-m-file", "--out-dir"):
        ap.add_argument(k, required=True, type=Path)
    ap.add_argument("--counts", action="store_true")
    a = ap.parse_args(argv)
    if not a.counts:
        lk = lock()
        files = (a.catalog, a.rates, a.w1_m_file, a.curated / "INGESTION_MANIFEST.v4.json")
        given = {f.name: lk.digest(f.read_bytes()) for f in files}
        if why := lk.refusal(DOCS / "FREEZE.json", given, REPO):
            print(f"REFUSED: {why}")
            return 2
    a.out_dir.mkdir(parents=True, exist_ok=True)
    cfg = tg.config(a.curated, run.SYMBOL, a.catalog, a.rates, a.w1_m_file)
    if a.counts:
        (a.out_dir / "GM_COUNTS.json").write_text(json.dumps(counts(cfg), indent=1), encoding="utf-8")
        return 0
    runs = run.run_all(cfg, progress())
    report: dict[str, Any] = {"n_trials": run.N_TRIALS, "gate": wf.GATE, "runs": {}}
    for cap in run.CAPITALS:
        results = {t: run.evaluate({m: runs[t, cap, m, "full"] for m in run.MULTS}, cap) for t in run.TRIALS}
        final, sharpes = f6.finalize(results)
        report["runs"][f"{cap:g}-b"] = {
            "trial_sharpes": sharpes,
            "trials": {
                t: block(r, runs[t, cap, 1.0, "recent"], cap, a.out_dir / f"journal-{t}-{cap:g}.jsonl")
                for t, r in final.items()
            },
        }
    (a.out_dir / "report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
