"""Run the six F6 trials and write the report (prereg-v4 F6 spec, sections 6-12d).

    PYTHONPATH=. python scripts/f6_run.py --curated DIR --catalog gaps_catalog_v3_1.json --rates policy_rates.csv \
        --w1-m-file w1_m_final.json --workers 10 --cache CACHE_DIR --capital 50 100 --views a b --out-dir OUT

DECISION run: every (trial x capital x view) is ONE continuous account from the first walk-forward test month to 2026-10 (the 10/15/20 %
rules, daily loss, mark-to-market drawdown and the 20 % stop live on that one account). Demo gate (view b), DSR (N = 141, pool = all
trials of the run), cost x1.25 and the mandatory table are read from it. ``--diagnostics`` adds the fresh-account-per-block run: it shows
WHEN the strategy worked and what happens after a stop, and decides nothing. Writes ``report.json`` and one trade journal per unit.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from vektorix.backtest import f6_report as rpt
from vektorix.backtest import f6_runner as run
from vektorix.backtest import f6_trials as trials
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.risk_guard import ny17_day
from vektorix.backtest.trials import CONTRACT

DIGITS = {"EURUSD": 5, "GBPUSD": 5, "XAUUSD": 3}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--curated", required=True, type=Path)
    ap.add_argument("--catalog", required=True, type=Path)
    ap.add_argument("--rates", required=True, type=Path)
    ap.add_argument("--w1-m-file", required=True, type=Path)
    ap.add_argument("--capital", nargs="+", type=float, default=[50.0, 100.0])
    ap.add_argument("--views", nargs="+", choices=run.VIEWS, default=["a", "b"])
    ap.add_argument("--trials", nargs="*", help="trial ids (default: all six active F6 trials)")
    ap.add_argument(
        "--workers",
        type=int,
        default=1,
        help="processes over units; the result equals the sequential run exactly",
    )
    ap.add_argument(
        "--cache",
        type=Path,
        help="folder for the bars + plans of each symbol (computed once, shared by the workers)",
    )
    ap.add_argument(
        "--diagnostics",
        action="store_true",
        help="also run a fresh account per block (decides nothing)",
    )
    ap.add_argument("--out-dir", required=True, type=Path)
    a = ap.parse_args(argv)
    reg = {t["id"]: t for t in trials.build()["trials"] if t["status"] == "DRAFT"}
    ids = a.trials or list(reg)
    if set(ids) - set(reg):
        print(f"REFUSED: not in the F6 registry: {sorted(set(ids) - set(reg))}", file=sys.stderr)
        return 2
    groups = [(cap, view) for cap in a.capital for view in a.views]

    def units(mode: str) -> list[run.Unit]:
        return [
            run.Unit(
                tid,
                run.RunConfig(
                    root=a.curated,
                    symbol=reg[tid]["instrument"],
                    variant=tid.rsplit("-", 1)[1],
                    capital=cap,
                    view=view,
                    catalog=a.catalog,
                    rates=a.rates,
                    m_file=a.w1_m_file,
                ),
                mode=mode,
            )
            for cap, view in groups
            for tid in ids
        ]

    a.out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    plan = units("continuous") + (units("blocks") if a.diagnostics else [])
    results = run.run_units(plan, workers=a.workers, cache=a.cache)
    print(
        f"{len(plan)} units in {time.monotonic() - t0:.0f}s with {a.workers} worker(s)", flush=True
    )
    n = len(groups) * len(ids)
    report: dict[str, object] = {
        "n_trials": run.N_TRIALS,
        "gate": wf.GATE,
        "decision": "continuous account",
        "runs": {},
        "tick_cleaning": {
            sym: run.tick_report(a.curated, sym)
            for sym in sorted({reg[t]["instrument"] for t in ids})
        },
    }
    for k, (cap, view) in enumerate(groups):
        res = dict(zip(ids, results[k * len(ids) : (k + 1) * len(ids)], strict=True))
        final, sharpes = run.finalize(res)
        block: dict[str, object] = {"trial_sharpes": sharpes, "trials": {}}
        for tid, r in final.items():
            sym = reg[tid]["instrument"]
            journal = a.out_dir / f"journal-{tid}-{cap:g}-{view}.jsonl"
            block["trials"][tid] = {  # type: ignore[index]
                "table": rpt.table(r, cap, CONTRACT[sym], DIGITS[sym]),
                "dsr": r.dsr,
                "net_cost_x1.25": r.by_cost[1.25].net_usd,
                "max_dd_closed_pct": 100.0 * run.closed_dd(r, cap),
                "gate": wf.demo_gate(r),
                "by_period_of_the_continuous_run": [
                    {
                        "label": q.label,
                        "trades": q.trades,
                        "net_usd": q.net_usd,
                        "pf": q.profit_factor,
                        "max_dd": q.max_dd,
                    }
                    for q in wf.by_period(r.base, run.blocks(), day_of=ny17_day)
                ],
                "journal": journal.name,
                "journal_rows": rpt.write_journal(journal, r),
            }
        if a.diagnostics:
            diag = results[n + k * len(ids) : n + (k + 1) * len(ids)]
            block["diagnostics_fresh_account_per_block"] = {
                tid: [
                    {
                        "label": p.label,
                        "trades": p.trades,
                        "net_usd": p.net_usd,
                        "pf": p.profit_factor,
                        "max_dd": p.max_dd,
                    }
                    for p in d.base.periods
                ]
                for tid, d in zip(ids, diag, strict=True)
            }
        report["runs"][f"{cap:g}-{view}"] = block  # type: ignore[index]
    (a.out_dir / "report.json").write_text(
        json.dumps(report, indent=1, default=str), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
