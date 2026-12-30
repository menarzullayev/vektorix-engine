"""TQ-7: how many F2 signals are there? COUNTS ONLY - no profit, no exit statistic, no balance is written.

  f2_signal_counts.py --curated DIR --catalog gaps_catalog.json --symbol EURUSD --months 2016-01:2017-03
                      --k 0.5,1.0,1.5 --out counts_EURUSD.json

Runs the F2 reference (cost view BASE / SWAP0, data policy P0, L3 applied, warm-up = the first 20 table days) over the
months and writes, per ``k``: trading days in the table, days with a window range, days with a signal (a formed signal
ends as exactly one ENTRY or one SKIP), entries, every skip reason with its count and the no-signal reasons with their
counts. The months are checked against tier B (2016-01 .. 2017-03) BEFORE any tick file is opened.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f2_reference as f2
from vektorix.backtest import f2_windows as w
from vektorix.backtest.data_policy import GapIndex
from vektorix.backtest.trials import CONTRACT, load_ticks, month_range

NO_SIGNAL_REASONS = ("THIN_WINDOW", "WARMUP_M20", "NO_B", "R_ZERO", "BELOW_K")  # v0.4: THIN_WINDOW first (A-4)


def counts_for(log: f2.Log) -> dict[str, Any]:
    decisions = Counter((r[10], r[11]) for r in log.days)
    signal_days = sum(n for (dec, _), n in decisions.items() if dec in ("ENTRY", "SKIP"))
    return {
        "trading_days_in_table": len(log.days),
        "days_with_window_ticks": sum(1 for r in log.days if r[7] > 0),
        "days_with_signal": signal_days,
        "entries": decisions[("ENTRY", "SIGNAL")],
        "skips": {reason: decisions[("SKIP", reason)] for reason in f2.SKIP_REASONS},
        "no_signal": {reason: decisions[("NO_SIGNAL", reason)] for reason in NO_SIGNAL_REASONS},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--curated", required=True)
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--symbol", required=True, choices=sorted(CONTRACT))
    ap.add_argument("--months", required=True, help="FIRST:LAST, inside 2016-01:2017-03")
    ap.add_argument("--k", default="0.5,1.0,1.5")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    first, last = a.months.split(":")
    months = w.assert_tier_b(month_range(first, last))  # PermissionError before any file is opened
    ks = [float(x) for x in a.k.split(",")]
    variants = [f2.Variant.of(k) for k in ks]
    catalog = json.loads(Path(a.catalog).read_text(encoding="utf-8"))
    closures = w.holiday_closures(catalog, a.symbol)
    windows = w.build_days(months, closures, a.symbol)
    gap_index = GapIndex.from_catalog(catalog, a.symbol)

    ts, bid, ask, digits = load_ticks(Path(a.curated), a.symbol, months)
    sc = cost_model.scenario("BASE", "SWAP0", a.symbol)
    bid, ask = cost_model.stress_ticks(bid, ask, sc.spread_mult, inplace=True)
    times, weights = cost_model.rollovers(int(ts[0]), int(ts[-1]))
    costs = cost_model.Costs(sc, times, weights)
    spec = f2.Spec(digits=digits, contract_size=CONTRACT[a.symbol], s_med=f2.S_MED_FROZEN[a.symbol])

    results: dict[str, Any] = {}
    for k, variant in zip(ks, variants, strict=True):
        log = f2.run(ts, bid, ask, windows, spec, variant, in_gap=gap_index.in_gap, costs=costs)
        results[str(k)] = counts_for(log)
        del log
    out = {
        "symbol": a.symbol, "months": [months[0], months[-1]], "ticks": len(ts), "cost_view": "BASE/SWAP0", "policy": "P0",
        "l3": {"s_med": spec.s_med, "min_stop_points": spec.cost_mult * spec.s_med},
        "holiday_days_removed": len(w.build_days(months)) - len(windows),
        "warm_up_days": spec.m20_days, "note": "counts only: no profit, exit statistic or balance is computed or stored",
        "results": results,
    }
    Path(a.out).write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"{a.symbol}: {len(windows)} table days, k = {a.k} -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
