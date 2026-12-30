"""Run the 45 TG channel trials and write the report. REFUSES to start unless the frozen specification is audited and unchanged.

    PYTHONPATH=. python scripts/tg_run.py --curated DIR --catalog gaps_catalog_v3_1.json --rates policy_rates.csv \
        --w1-m-file w1_m_final.json --out-dir OUT [--counts]

``--counts`` only counts the plans and those whose stop fits 3 % of the deposit at the minimum lot (no price after an entry
is used for a result) and is always allowed. The lock is the one of ``scripts/f10_run.py`` with ``docs/research/tg/FREEZE.json``.
Decision: view (b), one continuous account per trial and deposit, ``walk_forward.demo_gate``.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest import f6_report as rpt
from vektorix.backtest import f6_runner as f6
from vektorix.backtest import tg_runner as run
from vektorix.backtest import tg_signals as sig
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.risk_guard import ny17_day

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs/research/tg"
INPUTS = "docs/research/tg/TG_INPUTS.json"
FROZEN = (
    "docs/research/tg/PREREG_V4_TG_SPEC.md",
    "docs/research/tg/TRIAL_REGISTRY_v4_TG.json",
    INPUTS,
    "scripts/tg_run.py",
    "scripts/f10_run.py",
    "vektorix/adapters/market_data/exness_ingest.py",
    *(
        f"vektorix/backtest/{m}.py"
        for m in ("tg_runner", "tg_signals", "f6_data", "f6_replay", "f6_report", "f6_runner", "f6_seasonality", "f6_signals",
                  "f6_walkforward", "costs", "data_policy", "f1_reference", "f2_reference", "gap_stress", "mt5_ticks", "risk_guard",
                  "selection_stats", "tick_bars", "trials", "w1_swap", "walk_forward")
    ),
)  # fmt: skip


def lock() -> Any:
    """``f10_run`` with this family's frozen files: the same refusal rules."""
    spec = importlib.util.spec_from_file_location("tg_lock", REPO / "scripts/f10_run.py")
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.FROZEN, m.INPUTS = FROZEN, INPUTS
    return m


def registry() -> dict[str, Any]:
    return {
        "registry_version": "4-TG-fragment",
        "status": "DRAFT",
        "window": list(run.WINDOW),
        "dsr_n": run.N_TRIALS,
        "n_sharpes": run.N_SHARPES,
        "gate": wf.GATE,
        "trials": [
            {"id": t, "strategy": n, "instrument": s, "timeframe_min": sig.STRATEGIES[n][0], "status": "DRAFT", "runs": []}
            for t, (n, s) in sig.TRIALS.items()
        ],
    }


def _log(line: str) -> None:
    print(line, flush=True)


def _config(a: argparse.Namespace, symbol: str) -> f6.RunConfig:
    return run.config(a.curated, symbol, a.catalog, a.rates, a.w1_m_file)


def counts(a: argparse.Namespace, symbol: str) -> dict[str, Any]:
    cfg = _config(a, symbol)
    m1, _ = run.prepare(cfg, _log)
    lo, hi = wf.span_ms(*run.WINDOW)
    point = sig.SYMS[symbol].point
    usd = run.CONTRACT[symbol] * run.LOT  # per 1.0 of price at the minimum lot
    out: dict[str, Any] = {}
    for t, (name, s) in sig.TRIALS.items():
        if s != symbol or name == "turtle20":
            continue
        plans = [p for p in sig.plans(name, symbol, m1, run.CENT_SPREAD) if lo <= p.t < hi]
        at = np.clip(np.searchsorted(m1.t, [p.t for p in plans]), 0, len(m1.t) - 1)
        price = m1.o[at]  # the open of the entry minute
        loss = np.array([
            (p.stop_dist * point if p.stop_dist is not None else abs(x - p.stop_level * point)) * usd
            for p, x in zip(plans, price.tolist(), strict=True)
        ])  # fmt: skip
        out[t] = {"plans": len(plans), **{f"fits_3pct_${c:g}": int((loss <= 0.03 * c).sum()) for c in run.CAPITALS}}
    return out


def one_symbol(a: argparse.Namespace, symbol: str) -> dict[tuple[str, float], wf.WalkForwardResult]:
    t0 = time.monotonic()
    months = len(run.fd.check_months(run.fd.FIRST_MONTH, run.fd.LAST_MONTH)) + len(run.fd.check_months(*run.WINDOW))
    done = [0]

    def log(line: str) -> None:
        done[0] += 1
        el = time.monotonic() - t0
        _log(f"Progress: {line} ({done[0]}/{months}, {100 * done[0] / months:.0f}%), elapsed {el:.0f}s, "
             f"ETA {el / done[0] * (months - done[0]):.0f}s")  # fmt: skip

    runs = run.run_symbol(_config(a, symbol), log=log)
    return {
        (t, c): run.evaluate({m: runs[t, c, m] for m in run.MULTS}, c)
        for t, (_, s) in sig.TRIALS.items() if s == symbol for c in run.CAPITALS
    }  # fmt: skip


def block(tid: str, r: wf.WalkForwardResult, cap: float, journal: Path) -> dict[str, Any]:
    symbol = sig.TRIALS[tid][1]
    halves = [wf.Block(f"{a}..{b}", a, b) for a, b in f6._chunks(*run.WINDOW)]
    worst = min((t["net_usd"] for t in r.base.trades), default=0.0)
    return {
        # Smart NR exits on a bar close (no resting stop): its loss may exceed the planned 1-3 %
        "resting_stop": sig.TRIALS[tid][0] != "nr",
        "worst_trade_usd": worst,
        "worst_trade_pct_of_deposit": 100.0 * worst / cap,
        "table": rpt.table(r, cap, run.CONTRACT[symbol], run.DIGITS[symbol]),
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
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("--curated", "--catalog", "--rates", "--w1-m-file", "--out-dir"):
        ap.add_argument(k, required=True, type=Path)
    ap.add_argument("--counts", action="store_true")
    a = ap.parse_args(argv)
    lk = lock()
    if not a.counts:
        files = (a.catalog, a.rates, a.w1_m_file, a.curated / "INGESTION_MANIFEST.v4.json")
        given = {f.name: lk.digest(f.read_bytes()) for f in files}
        if why := lk.refusal(DOCS / "FREEZE.json", given, REPO):
            print(f"REFUSED: {why}")
            return 2
    a.out_dir.mkdir(parents=True, exist_ok=True)
    worker = counts if a.counts else one_symbol
    with ProcessPoolExecutor(2) as ex:  # 2 workers: RAM limit of the machine
        parts = list(ex.map(worker, [a] * len(sig.ALL), sig.ALL))
    merged: dict[Any, Any] = {k: v for p in parts for k, v in p.items()}
    if a.counts:
        (a.out_dir / "TG_COUNTS.json").write_text(json.dumps(merged, indent=1), encoding="utf-8")
        return 0
    report: dict[str, Any] = {"n_trials": run.N_TRIALS, "gate": wf.GATE, "runs": {}}
    for cap in run.CAPITALS:
        final, sharpes = f6.finalize({t: merged[t, cap] for t in sig.TRIALS})
        report["runs"][f"{cap:g}-b"] = {
            "trial_sharpes": sharpes,
            "trials": {t: block(t, r, cap, a.out_dir / f"journal-{t}-{cap:g}.jsonl") for t, r in final.items()},
        }
    (a.out_dir / "report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
