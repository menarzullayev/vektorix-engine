"""Reference vs NautilusTrader parity of F1 / F3 / F4 on real tier-B ticks (2016-01 .. 2017-03 only). NOT a backtest.

  family_engine_compare.py --family f1 --curated DIR --catalog FILE --symbol SYM --months 2016-01:2017-03
                           --variant 1 --cost V2S1 --swap SWAP0 --policy P0 --out FILE.json

Variants: F1 target ``1`` | ``2`` | ``none``; F3 ``m`` ``1`` | ``1.5`` | ``2``; F4 ``N`` ``10`` | ``20`` | ``60``. The signal
reads the RAW bid, the execution the stressed quotes (A-3). Output: counts per event kind, the G9 data-defect share,
the first differing row per table and SHA-256 digests - no profit, balance or exit statistic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from fractions import Fraction
from pathlib import Path
from typing import Any

from vektorix.backtest import (
    f1_nautilus,
    f1_reference,
    f1_windows,
    f2_nautilus,
    f2_reference,
    f3_nautilus,
    f3_reference,
    f4_nautilus,
    f4_reference,
    family_trials,
    gap_stress,
    w1_swap,
)
from vektorix.backtest import f2_windows as w
from vektorix.backtest.data_policy import GapIndex, block_codes
from vektorix.backtest.f2_reference import G9_MAX_SHARE
from vektorix.backtest.trials import CONTRACT, load_flags, load_ticks, month_range

DATA_DEFECT = f1_reference.DATA_DEFECT_REASONS  # one definition (D-109, audit L-17)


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


def family(name: str, symbol: str, digits: int, variant: str, months: list[str], closures: list[tuple[int, int]]):
    s_med = f1_reference.S_MED_FROZEN[symbol]
    if name == "f1":
        tp = None if variant == "none" else float(variant)
        return (f1_reference, f1_nautilus, f1_reference.Spec(digits=digits, contract_size=CONTRACT[symbol], s_med=s_med),
                f1_reference.Variant.of(tp), f1_windows.build_days(months, closures, symbol))
    days = w.build_days(months, closures, symbol)
    if name == "f2":
        return (f2_reference, f2_nautilus, f2_reference.Spec(digits=digits, contract_size=CONTRACT[symbol], s_med=s_med),
                f2_reference.Variant.of(float(variant)), days)
    if name == "f3":
        return (f3_reference, f3_nautilus, f3_reference.make_spec(digits, CONTRACT[symbol], s_med),
                f3_reference.Variant.of(float(variant)), days)
    if name == "f4":
        return (f4_reference, f4_nautilus, f4_reference.make_spec(digits, CONTRACT[symbol], s_med, symbol),
                f4_reference.Variant.of(int(variant)), days)
    raise SystemExit(f"unknown family {name}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("curated", "catalog", "out", "variant", "cost", "swap"):
        ap.add_argument(f"--{name}", required=True)
    ap.add_argument("--family", required=True, choices=("f1", "f2", "f3", "f4"))
    ap.add_argument("--symbol", required=True, choices=sorted(CONTRACT))
    ap.add_argument("--months", required=True)
    ap.add_argument("--policy", default="P0", choices=("P0", "P1", "P2"))
    ap.add_argument("--gap", default="GH", choices=gap_stress.GAP_VIEWS, help="G-stress view (a one-tick transformation of the quotes)")
    ap.add_argument("--rates", default=None, help="policy_rates.csv, for --swap W1")
    ap.add_argument("--w1-m", action="append", default=None, help="SYMBOL=value, annual fraction, for --swap W1")
    a = ap.parse_args(argv)
    first, last = a.months.split(":")
    months = w.assert_tier_b(month_range(first, last))  # refused before any data file is opened
    catalog = json.loads(Path(a.catalog).read_text(encoding="utf-8"))
    gap_index = GapIndex.from_catalog(catalog, a.symbol)
    ts, bid, ask, digits = load_ticks(Path(a.curated), a.symbol, months)
    ref_mod, nt_mod, spec, variant, windows = family(a.family, a.symbol, digits, a.variant, months,
                                                     w.holiday_closures(catalog, a.symbol))
    blocked = None
    if a.policy != "P0":
        blocked = block_codes(a.policy, load_flags(Path(a.curated), a.symbol, months), ts, gap_index)
    w1 = None
    if a.swap == "W1":
        if not a.rates or not a.w1_m:
            raise SystemExit("--swap W1 needs --rates and --w1-m SYMBOL=value")
        w1 = w1_swap.W1Config(w1_swap.PolicyRates.from_csv(Path(a.rates)), w1_swap.parse_m_args(a.w1_m))
    # the same view builder as the trial runner: spread stress, G-stress shifts on the execution quotes, raw signal quotes, W1 costs
    view = family_trials.prepare_view(a.family.upper(), a.symbol, ts, bid, ask, a.cost, a.swap, a.gap, gap_stress.closures_of(catalog, a.symbol), w1, blocked)
    bid, ask, costs, raw_bid = view.bid, view.ask, view.costs, view.raw_bid
    extra = {"signal_ask": view.raw_ask} if a.family == "f1" else {}
    t0 = time.perf_counter()
    ref = ref_mod.run(ts, bid, ask, windows, spec, variant, in_gap=gap_index.in_gap, costs=costs, blocked=view.blocked, signal_bid=raw_bid, **extra)
    t_ref = time.perf_counter() - t0
    t0 = time.perf_counter()
    nt = nt_mod.run(ts, bid, ask, windows, spec, variant, in_gap=gap_index.in_gap, costs=costs, blocked=view.blocked, signal_bid=raw_bid, **extra)
    t_nt = time.perf_counter() - t0
    tables = {name: compare(_rows(getattr(ref, name)), _rows(getattr(nt, name))) for name in ("days", "events", "costs")}
    kinds: dict[str, int] = {}
    for e in ref.events:
        key = f"{e[2]}:{e[7]}"
        kinds[key] = kinds.get(key, 0) + 1
    entries = kinds.get("ENTRY:SIGNAL", 0)
    defects = sum(kinds.get(f"EXIT:{r}", 0) for r in DATA_DEFECT)
    out = {"family": a.family, "symbol": a.symbol, "months": [months[0], months[-1]], "variant": a.variant, "cost": a.cost,
           "swap": a.swap, "gap": a.gap, "gap_stress": view.gap, "policy": a.policy, "catalog_sha256": hashlib.sha256(Path(a.catalog).read_bytes()).hexdigest(),
           "ticks": len(ts), "table_days": len(windows), "event_kinds_reference": kinds, "tables": tables,
           "parity": all(t["equal"] for t in tables.values()),
           "g9": {"entries": entries, "data_defect_exits": defects, "unexplained": entries > 0 and Fraction(defects, entries) > G9_MAX_SHARE},
           "seconds": {"reference": round(t_ref, 1), "nautilus": round(t_nt, 1)},
           "note": "parity only: no profit, balance or exit statistic"}
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"{a.family} {a.symbol} {a.variant} {a.cost}/{a.swap}/{a.policy}: parity {out['parity']}")
    return 0 if out["parity"] else 1


if __name__ == "__main__":
    sys.exit(main())
