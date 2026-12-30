"""Reference vs NautilusTrader parity of F2 on real tier-B ticks (2016-01 .. 2017-03 only). NOT a backtest.

  f2_engine_compare.py --curated DIR --catalog FILE --symbol SYM --months 2016-01:2017-03 --k 0.5
                       --cost V2S1 --swap SWAP0 --policy P0 --out FILE.json

Runs ``f2_reference.run`` and ``f2_nautilus.run`` on the same stressed ticks, day table, gap index, cost model and
policy array, and compares the three logs row by row. v0.4 (A-3): the signal reads the RAW bid (a copy kept before the
spread stress), the execution the stressed quotes. The output holds only counts, the first differing row index
per table and SHA-256 digests of the logs - no profit, balance or exit statistic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f2_nautilus as f2n
from vektorix.backtest import f2_reference as f2
from vektorix.backtest import f2_windows as w
from vektorix.backtest.data_policy import GapIndex, block_codes
from vektorix.backtest.trials import CONTRACT, load_flags, load_ticks, month_range


def _cell(v: Any) -> str:
    if isinstance(v, float):
        return "nan" if math.isnan(v) else f"{v:.6f}"
    return str(v)


def _rows(rows: list[tuple[Any, ...]]) -> list[str]:
    return [",".join(_cell(v) for v in r) for r in rows]


def compare(a: list[str], b: list[str]) -> dict[str, Any]:
    first = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), None)
    if first is None and len(a) != len(b):
        first = min(len(a), len(b))
    return {"rows_reference": len(a), "rows_nautilus": len(b), "equal": first is None, "first_difference_row": first,
            "sha256_reference": hashlib.sha256("\n".join(a).encode()).hexdigest()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("curated", "catalog", "out"):
        ap.add_argument(f"--{name}", required=True)
    ap.add_argument("--symbol", required=True, choices=sorted(CONTRACT))
    ap.add_argument("--months", required=True)
    ap.add_argument("--k", required=True, type=float)
    ap.add_argument("--cost", required=True)
    ap.add_argument("--swap", required=True)
    ap.add_argument("--policy", default="P0", choices=("P0", "P1", "P2"))
    ap.add_argument("--trade-from-days", type=int, default=0, help="index of the first table day on which entries are allowed")
    a = ap.parse_args(argv)

    first, last = a.months.split(":")
    months = w.assert_tier_b(month_range(first, last))  # refuses any month outside 2016-01..2017-03 before reading data
    catalog = json.loads(Path(a.catalog).read_text(encoding="utf-8"))
    windows = w.build_days(months, w.holiday_closures(catalog, a.symbol), a.symbol)
    gap_index = GapIndex.from_catalog(catalog, a.symbol)
    ts, bid, ask, digits = load_ticks(Path(a.curated), a.symbol, months)
    blocked = None
    if a.policy != "P0":
        blocked = block_codes(a.policy, load_flags(Path(a.curated), a.symbol, months), ts, gap_index)
    sc = cost_model.scenario(a.cost, a.swap, a.symbol)
    raw_bid = bid.copy() if sc.spread_mult != 1.0 else None  # A-3: ``stress_ticks`` overwrites; None = the bid is already raw
    bid, ask = cost_model.stress_ticks(bid, ask, sc.spread_mult, inplace=True)
    times, weights = cost_model.rollovers(int(ts[0]), int(ts[-1]))
    costs = cost_model.Costs(sc, times, weights)
    spec = f2.Spec(digits=digits, contract_size=CONTRACT[a.symbol], s_med=f2.S_MED_FROZEN[a.symbol])
    variant = f2.Variant.of(a.k)
    trade_from = 0
    if a.trade_from_days:
        import numpy as np

        trade_from = int(np.searchsorted(ts, int(windows[a.trade_from_days][1]), side="left"))

    t0 = time.perf_counter()
    ref = f2.run(ts, bid, ask, windows, spec, variant, trade_from=trade_from, in_gap=gap_index.in_gap, costs=costs, blocked=blocked,
                 signal_bid=raw_bid)
    t_ref = time.perf_counter() - t0
    t0 = time.perf_counter()
    nt = f2n.run(ts, bid, ask, windows, spec, variant, trade_from=trade_from, in_gap=gap_index.in_gap, costs=costs, blocked=blocked,
                 signal_bid=raw_bid)
    t_nt = time.perf_counter() - t0

    tables = {name: compare(_rows(getattr(ref, name)), _rows(getattr(nt, name))) for name in ("days", "events", "costs")}
    kinds: dict[str, int] = {}
    for e in ref.events:
        key = f"{e[2]}:{e[7]}"
        kinds[key] = kinds.get(key, 0) + 1
    out = {"symbol": a.symbol, "months": [months[0], months[-1]], "k": a.k, "cost": a.cost, "swap": a.swap, "policy": a.policy,
           "ticks": len(ts), "table_days": len(windows), "event_kinds_reference": kinds, "tables": tables,
           "parity": all(t["equal"] for t in tables.values()), "seconds": {"reference": round(t_ref, 1), "nautilus": round(t_nt, 1)},
           "note": "parity only: no profit, balance or exit statistic"}
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"{a.symbol} k={a.k} {a.cost}/{a.swap}/{a.policy}: parity {out['parity']}")
    return 0 if out["parity"] else 1


if __name__ == "__main__":
    sys.exit(main())
