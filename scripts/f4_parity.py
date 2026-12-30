"""F4 execution parity: the MT5 expert advisor (mql5/F4_Parity.mq5) against the engine-free reference. NOT a backtest.

  prepare ROOT CATALOG SYMBOL YYYY-MM N COST SWAP WORK [POLICY] [WARM_MONTHS]
      real tier-B month plus WARM_MONTHS months before it (default 1; N = 60 needs 61 closes: at least 3, enforced). 2016-01 .. 2017-03 only,
      refused BEFORE any tick file is opened. N: 10 | 20 | 60.   COST: BASE | SS06A | SS06B | V2S0 | V2S1.
      SWAP: SWAP0 | SWAPCUR | SWAP2X.   POLICY: P0 (default) | P1 | P2.  Writes, in WORK, the shared tick hand-over <data>.tk
      (named like the F2 parity file of the same symbol / month / warm-up / spread stress, reused when it holds exactly these
      ticks) and, per case <name>: .windows.csv (the F2 table + reopen_ms, week_exit_ms, holiday_week, entry_day, all taken
      from f4_reference), .gaps.csv, .rollovers.csv, [.policy.csv], .ref.days.csv, .ref.events.csv, .ref.costs.csv and
      <name>.json (the inputs of mt5/run_f4_parity.ps1).
  synthetic WORK SCENARIO [COST SWAP]
      one scenario of tests/fixtures/f4_scenarios.py: H-01 H-01-N20 H-01-N60 H-02 .. H-16 (see the fixture), rw<seed>[n20|n60]
      (random walk, EURUSD scale), rwx<seed>[n20|n60] (gold scale).
  compare WORK NAME MT5_OUT_DIR
      as f2_parity / f1_parity (shared code): days / events / costs row by row, tick count, tester journal.

The signal reads the RAW bid, the execution the stressed quotes (A-3); the EA recovers the raw bid of every tick itself.
No profit, balance or performance figure is computed for output. Exit code of ``compare``: 0 only when everything PASSes.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import f2_parity as fp

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f2_windows as w
from vektorix.backtest import f4_reference as f4
from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest.data_policy import BLOCKING_GAP_KINDS, GapIndex, block_codes

CONTRACT = fp.CONTRACT
TABLES = fp.TABLES
EA_NAME = "F4_Parity"
EA_DIR = "f4"  # subfolder of the common files folder
REAL_DATA_PREFIX = "F2D"  # the custom symbol of the F2 parity with the same ticks (same file content, same name: imported once)
compare = fp.compare
print_result = fp.print_result
read_csv = fp.read_csv
months_back = fp.months_back
cell = fp.cell
tester_date = fp.tester_date
validate_name = fp.validate_name
unstress_bid = fp.unstress_bid
policy_lines = fp.policy_lines

N_TEXT = {"10": 10, "20": 20, "60": 60}
MIN_WARM = {10: 1, 20: 1, 60: 3}  # warm-up months: max(N, 20) + 1 closes before the first test-month bar can signal
WINDOW_HEADER = ("day_key", "t0_ms", "t1_ms", "exit_ms", "dst_offset_min", "rollover_ms", "reopen_ms", "week_exit_ms", "holiday_week",
                 "entry_day")


def n_value(text: str) -> int:
    if text not in N_TEXT:
        raise ValueError(f"N must be one of 10, 20, 60, got {text}")
    return N_TEXT[text]


def window_rows(windows: Sequence[w.Day], symbol: str) -> list[tuple[Any, ...]]:
    """The F2 table with the instants and flags the EA does not compute: one source, ``f4_reference``."""
    weeks = f4.week_exits(windows, symbol)
    out = []
    for r in windows:
        d = date.fromisoformat(r.day_key)
        iso = d.isocalendar()
        out.append((*r, f4.reopen_ms(r.day_key, r.rollover_ms, symbol), weeks[(iso[0], iso[1])],
                    int(f4.holiday_week(d, symbol)), int(d.weekday() <= 2)))
    return out


def write_windows(rows: Sequence[Sequence[Any]], path: Path) -> None:
    fp.write_text(path, [",".join(WINDOW_HEADER), *(",".join(str(v) for v in r) for r in rows)])


def build_case(work: Path, name: str, data: str, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int, symbol: str,
               windows: Sequence[w.Day], n: int, spec: f4.Spec, trade_from: int, gaps: Sequence[tuple[int, int]],
               in_gap: Callable[[int, int], bool] | None, sc: cost_model.Scenario, blocked: np.ndarray | None,
               extra_meta: dict[str, Any] | None = None, *, raw_bid: np.ndarray | None = None) -> f4.Log:
    """Write every input file of one case and its reference log. ``bid`` / ``ask`` are the ticks the EA will receive (the
    stressed view); ``raw_bid`` is the bid the signal reads (``None`` = ``bid``, a view without spread stress)."""
    validate_name(name)
    validate_name(data)
    if len(ts) == 0 or len(bid) != len(ts) or len(ask) != len(ts):
        raise ValueError(f"{name}: ts, bid and ask must be non-empty and of one length")
    if (np.diff(ts) < 0).any():
        raise ValueError(f"{name}: time goes backwards")
    if not 0 <= trade_from < len(ts):
        raise ValueError(f"{name}: trade_from {trade_from} outside 0..{len(ts) - 1}")
    if raw_bid is not None and len(raw_bid) != len(ts):
        raise ValueError(f"{name}: {len(raw_bid)} raw bids for {len(ts)} ticks")
    recover = sc.spread_mult != 1.0 or raw_bid is not None
    if recover and not np.array_equal(unstress_bid(bid, ask, sc.spread_mult), bid if raw_bid is None else raw_bid):
        raise ValueError(f"{name}: the raw bid cannot be recovered from the stressed ticks with multiplier {sc.spread_mult}")
    work.mkdir(parents=True, exist_ok=True)
    if not fp.tk_is_current(work / f"{data}.tk", ts, bid, ask, digits):
        entry = mt.write_tk(work / f"{data}.tk", ts, bid, ask, digits)
        (work / f"{data}.tk.json").write_text(json.dumps(entry), encoding="utf-8")
        (work / f"{data}.imported").unlink(missing_ok=True)  # the custom symbol must be imported again
    write_windows(window_rows(windows, symbol), work / f"{name}.windows.csv")
    fp.write_text(work / f"{name}.gaps.csv", ["start_msc,end_msc", *(f"{a},{b}" for a, b in gaps)])
    times, weights = cost_model.rollovers(int(ts[0]), int(ts[-1]))
    fp.write_text(work / f"{name}.rollovers.csv", ["rollover_msc,weight", *(f"{t},{wt}" for t, wt in zip(times, weights, strict=True))])
    refused = 0
    policy_inputs: dict[str, Any] = {}
    (work / f"{name}.policy.csv").unlink(missing_ok=True)
    if blocked is not None:
        if len(blocked) != len(ts):
            raise ValueError(f"{name}: {len(blocked)} policy codes for {len(ts)} ticks")
        lines = policy_lines(blocked, ts)
        refused = len(lines) - 1
        fp.write_text(work / f"{name}.policy.csv", lines)
        policy_inputs = {"InpPolicyFile": f"{EA_DIR}\\{name}.policy.csv"}
    log = f4.run(ts, bid, ask, windows, spec, f4.Variant(n), trade_from=trade_from, in_gap=in_gap,
                 costs=cost_model.Costs(sc, times, weights), blocked=blocked, signal_bid=raw_bid)
    fp.write_reference(work, name, log, ts)  # type: ignore[arg-type]
    ea_inputs: dict[str, Any] = {
        "InpName": name, "InpDigits": digits, "InpContract": spec.contract_size, "InpLotStep": spec.lot_step, "InpLotMin": spec.lot_min,
        "InpLotMax": spec.lot_max, "InpLeverage": spec.leverage, "InpStartBalance": spec.start_balance, "InpRisk": spec.risk,
        "InpSMed": spec.s_med, "InpCostMult": spec.cost_mult, "InpLateMs": spec.late_ms, "InpSpreadMult": sc.spread_mult, "InpN": n, "InpTradeFromMsc": int(ts[trade_from]),
        "InpEndMsc": int(ts[-1]), "InpEndTicks": len(ts), "InpWindowsFile": f"{EA_DIR}\\{name}.windows.csv",
        "InpGapsFile": f"{EA_DIR}\\{name}.gaps.csv", "InpCommon": "true", "InpSlipPoints": sc.slip_points,
        "InpSlipSpreadMult": sc.slip_spread_mult, "InpCommissionPerLot": sc.commission_per_lot, "InpSwapLong": sc.swap_long,
        "InpSwapShort": sc.swap_short, "InpRolloversFile": f"{EA_DIR}\\{name}.rollovers.csv",
    } | policy_inputs
    meta: dict[str, Any] = {
        "name": name, "data": data, "tester_symbol": data.replace("-", "_"), "symbol": symbol, "digits": digits, "n": n,
        "scenario": sc.name, "ea": EA_NAME, "ea_dir": EA_DIR, "ticks": len(ts), "trade_from_index": trade_from,
        "trade_from_msc": int(ts[trade_from]), "end_msc": int(ts[-1]), "from": tester_date(int(ts[0])),
        "to": tester_date(int(ts[-1]) + 2 * fp.DAY),  # one day longer than the data
        "days": len(windows), "blocking_gaps": len(gaps), "rollovers": len(times), "policy_refused_ticks": refused,
        "ea_inputs": ea_inputs, "ref_days": len(log.days), "ref_events": len(log.events), "ref_costs": len(log.costs),
    } | (extra_meta or {})
    (work / f"{name}.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    kinds: dict[str, int] = {}
    for e in log.events:
        kinds[e[2]] = kinds.get(e[2], 0) + 1
    decisions: dict[str, int] = {}
    for d in log.days:
        decisions[d[8]] = decisions.get(d[8], 0) + 1
    exits: dict[str, int] = {}
    for e in log.events:
        if e[2] == "EXIT":
            exits[e[7]] = exits.get(e[7], 0) + 1
    print(f"{name}: ticks {len(ts):,}, days {len(log.days)} {decisions}, events {kinds}, exits {exits}, closed {len(log.costs)}, "
          f"gaps {len(gaps)}, refused {refused}")
    return log


def prepare(root: Path, catalog: Path, symbol: str, month: str, n_text: str, cost: str, swap: str, work: Path, policy: str = "P0",
            warm: int = 1) -> f4.Log:
    """A real tier-B month. The month check comes first: nothing is read for a refused month."""
    if policy not in ("P0", "P1", "P2"):
        raise ValueError(f"policy {policy}: only P0, P1 and P2 are parity cases")
    if symbol not in CONTRACT:
        raise ValueError(f"unknown symbol {symbol}")
    if warm < 1:
        raise ValueError("at least one warm-up month is needed for the 21 bars")
    months = w.assert_tier_b(months_back(month, warm))  # PermissionError before any tick file is opened
    from vektorix.backtest import trials  # heavy import (pyarrow) only after the guard

    n = n_value(n_text)
    if warm < MIN_WARM[n]:  # N = 60 needs 61 closes: fewer warm-up months can never signal (D-109, audit L-10)
        raise ValueError(f"N = {n} needs at least {MIN_WARM[n]} warm-up months (61 closes for N = 60), got {warm}")
    sc = cost_model.scenario(cost, swap, symbol)
    data = f"{REAL_DATA_PREFIX}_{symbol}_{month}_w{warm}_x{round(sc.spread_mult * 10)}"
    name = f"F4_{symbol}_{month}_n{n}_{cost}_{swap}" + ("" if policy == "P0" else f"_{policy}")
    ts, bid, ask, digits = trials.load_ticks(root, symbol, months)
    import pyarrow.parquet as pq

    n_test = pq.read_metadata(root / symbol / f"{months[-1]}.parquet").num_rows  # the guarded, normalised month (audit L-12)
    raw_bid = bid
    bid, ask = cost_model.stress_ticks(bid, ask, sc.spread_mult)  # new arrays: ``raw_bid`` stays the unstressed bid
    catalog_json = json.loads(catalog.read_text(encoding="utf-8"))
    windows = w.build_days(months, w.holiday_closures(catalog_json, symbol), symbol)
    gaps = [(int(g["start_ms"]), int(g["end_ms"])) for g in catalog_json["gaps"] if g["symbol"] == symbol and g["kind"] in BLOCKING_GAP_KINDS
            and g["end_ms"] >= ts[0] and g["start_ms"] <= ts[-1]]
    gap_index = GapIndex.from_catalog(catalog_json, symbol)
    blocked = None
    if policy != "P0":
        flags = trials.load_flags(root, symbol, months)
        if len(flags) != len(ts):
            raise ValueError(f"{name}: {len(flags)} flags for {len(ts)} ticks")
        blocked = block_codes(policy, flags, ts, gap_index)
    spec = f4.make_spec(digits, CONTRACT[symbol], f4.S_MED_FROZEN[symbol], symbol)
    return build_case(work, name, data, ts, bid, ask, digits, symbol, windows, n, spec, len(ts) - n_test, gaps, gap_index.in_gap, sc,
                      blocked, {"month": month, "warm_months": warm, "months": months, "policy": policy, "cost": cost, "swap": swap,
                                "test_month_ticks": n_test}, raw_bid=raw_bid)


def load_scenario(text: str) -> Any:
    """``tests/fixtures/f4_scenarios.py`` is importable from the repository root, not from scripts/."""
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    mod = importlib.import_module("tests.fixtures.f4_scenarios")
    mtch = re.fullmatch(r"(rwx|rw)(\d+)(n20|n60)?", text)
    if mtch:
        nn = {"n20": 20, "n60": 60, None: 10}[mtch.group(3)]
        if mtch.group(1) == "rwx":
            return mod.random_walk(int(mtch.group(2)), days=90, n=nn, spec=mod.XAU, base=1_250_000, step=300, spread=160)
        return mod.random_walk(int(mtch.group(2)), n=nn)
    if text not in mod.ALL:
        raise ValueError(f"unknown scenario {text}; expected one of {sorted(mod.ALL)} or rw<seed>[n20|n60] / rwx<seed>[n20|n60]")
    return mod.ALL[text]()


def synthetic(work: Path, scenario_text: str, cost: str = "BASE", swap: str = "SWAP0") -> f4.Log:
    sc_obj = load_scenario(scenario_text)
    symbol = sc_obj.symbol
    cost_sc = cost_model.scenario(cost, swap, symbol)
    bid, ask = cost_model.stress_ticks(sc_obj.bid, sc_obj.ask, cost_sc.spread_mult)
    records = sc_obj.gap_records  # the catalogue records behind the fixture's ``in_gap``: the EA reads them from a file
    in_gap = GapIndex(records, symbol).in_gap if records else sc_obj.in_gap
    gaps = [(int(r["start_ms"]), int(r["end_ms"])) for r in records if r["kind"] in BLOCKING_GAP_KINDS]
    stem = re.sub(r"[^A-Za-z0-9]", "", scenario_text)
    data = f"F4S_{stem}_x{round(cost_sc.spread_mult * 10)}"
    name = f"F4S_{stem}_{cost}_{swap}"
    log = build_case(work, name, data, sc_obj.ts, bid, ask, sc_obj.spec.digits, symbol, sc_obj.windows, sc_obj.n, sc_obj.spec, sc_obj.trade_from,
                     gaps, in_gap, cost_sc, sc_obj.blocked, {"scenario_id": sc_obj.name, "synthetic": True}, raw_bid=sc_obj.bid)
    unmet = [f"{key}: {got} != {want}" for key, want in sc_obj.expected_days.items()
             if (got := next(((r[8], r[9]) for r in log.days if r[0] == key), None)) != want]
    if unmet:
        print(f"WARNING {name}: the reference differs from the hand-made expectation of the fixture: {unmet}")
    return log


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        raise SystemExit(__doc__)
    cmd = args[0]
    if cmd == "prepare" and len(args) >= 9:
        root, catalog, symbol, month, tp, cost, swap, work = args[1:9]
        prepare(Path(root), Path(catalog), symbol, month, tp, cost, swap, Path(work), args[9] if len(args) > 9 else "P0",
                int(args[10]) if len(args) > 10 else 1)
        return 0
    if cmd == "synthetic" and len(args) >= 3:
        synthetic(Path(args[1]), args[2], *(args[3:5] if len(args) >= 5 else ()))
        return 0
    if cmd == "compare" and len(args) == 4:
        result = compare(Path(args[1]), args[2], Path(args[3]))
        print_result(result)
        return 0 if result["verdict"] == "PASS" else 1
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main())
