"""F1 execution parity: the MT5 expert advisor (mql5/F1_Parity.mq5) against the engine-free reference. NOT a backtest.

  prepare ROOT CATALOG SYMBOL YYYY-MM TP COST SWAP WORK [POLICY] [WARM_MONTHS]
      real tier-B month (the warm-up months before it feed complete first days; 2016-01 .. 2017-03 only, refused BEFORE any
      tick file is opened). TP: 1 | 2 | none.   COST: BASE | SS06A | SS06B | V2S0 | V2S1.   SWAP: SWAP0 | SWAPCUR | SWAP2X.
      POLICY: P0 (default) | P1 | P2.  Writes, in WORK: the shared tick hand-over <data>.tk (the file of the F2 parity of the
      same symbol / month / warm-up / spread stress, reused when it already holds exactly these ticks) and, per case <name>:
      .windows.csv, .gaps.csv, .rollovers.csv, [.policy.csv], .ref.days.csv, .ref.events.csv, .ref.costs.csv and <name>.json
      (the inputs of mt5/run_f1_parity.ps1).
  synthetic WORK SCENARIO [COST SWAP]
      one scenario of tests/fixtures/f1_scenarios.py written the same way: F-01 F-01-T1 F-01-T2 F-02 F-02-T2 F-02-TN F-03
      F-03-T2 F-03-TN F-04 F-05 F-06 F-07, rw<seed>[t1|t2] (random walk, EURUSD scale), rwx<seed>[t1|t2] (gold scale).
  compare WORK NAME MT5_OUT_DIR
      days / events / costs, row by row against the reference: PASS or UNEXPLAINED per table; plus the tick count the EA saw and the
      tester journal (real-tick integrity). The comparison is the one of f2_parity (same file layouts).

The signal reads the RAW bid, the execution the stressed quotes (A-3): the EA recovers the raw bid of every tick itself
(``unstress_bid``, ``InpSpreadMult``); ``build_case`` proves on every tick that the inverse returns the raw bid the reference
used. A target is a limit order: the reference books it AT the target without slippage and the EA must log exactly that price.

Every table carries the decision log only: no profit, balance or performance figure is computed for output.
Exit code of ``compare``: 0 only when every table PASSes and the integrity checks hold.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
from collections.abc import Callable, Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import f2_parity as fp

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f1_reference as f1
from vektorix.backtest import f1_windows as fw
from vektorix.backtest import f2_windows as w
from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest.data_policy import BLOCKING_GAP_KINDS, GapIndex, block_codes

CONTRACT = fp.CONTRACT
TABLES = fp.TABLES
EA_NAME = "F1_Parity"
EA_DIR = "f1"  # subfolder of the common files folder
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

TP_TEXT = {"1": Fraction(1), "2": Fraction(2), "none": None}


def unstress_ask(bid: np.ndarray, ask: np.ndarray, mult: float) -> np.ndarray:
    """The raw ask behind every stressed tick (D-109, M-1): the raw bid of ``unstress_bid`` plus the unique raw spread whose
    stressed image is the stressed spread; the algorithm of the EA (``UnstressBid`` returns the raw spread too), in numpy."""
    raw_bid = unstress_bid(bid, ask, mult)
    if mult == 1.0:
        return ask.astype(np.int64)
    stressed = ask.astype(np.int64) - bid.astype(np.int64)
    base = np.floor(stressed / mult).astype(np.int64)
    raw_spread = np.zeros(len(bid), dtype=np.int64)
    for off in range(-2, 3):
        cand = base + off
        raw_spread = np.where(np.floor(mult * cand + 0.5).astype(np.int64) == stressed, cand, raw_spread)
    return raw_bid + raw_spread


def tp_variant(text: str) -> Fraction | None:
    if text not in TP_TEXT:
        raise ValueError(f"tp must be one of 1, 2, none, got {text}")
    return TP_TEXT[text]


def tp_code(tp: Fraction | None) -> str:
    return "none" if tp is None else str(int(tp))


def build_case(work: Path, name: str, data: str, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int, symbol: str,
               windows: Sequence[fw.F1Day], tp: Fraction | None, spec: f1.Spec, trade_from: int, gaps: Sequence[tuple[int, int]],
               in_gap: Callable[[int, int], bool] | None, sc: cost_model.Scenario, blocked: np.ndarray | None,
               extra_meta: dict[str, Any] | None = None, *, raw_bid: np.ndarray | None = None, raw_ask: np.ndarray | None = None) -> f1.Log:
    """Write every input file of one case and its reference log. ``bid`` / ``ask`` are the ticks the EA will receive (the
    stressed view); ``raw_bid`` / ``raw_ask`` are the quotes the signal reads (``None`` = the tick itself, a view without spread
    stress); the EA recovers both from the stressed tick."""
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
    if raw_ask is not None and len(raw_ask) != len(ts):
        raise ValueError(f"{name}: {len(raw_ask)} raw asks for {len(ts)} ticks")
    if recover and not np.array_equal(unstress_ask(bid, ask, sc.spread_mult), ask if raw_ask is None else raw_ask):
        raise ValueError(f"{name}: the raw ask cannot be recovered from the stressed ticks with multiplier {sc.spread_mult}")
    work.mkdir(parents=True, exist_ok=True)
    if not fp.tk_is_current(work / f"{data}.tk", ts, bid, ask, digits):
        entry = mt.write_tk(work / f"{data}.tk", ts, bid, ask, digits)
        (work / f"{data}.tk.json").write_text(json.dumps(entry), encoding="utf-8")
        (work / f"{data}.imported").unlink(missing_ok=True)  # the custom symbol must be imported again
    fw.write_csv(windows, work / f"{name}.windows.csv")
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
    log = f1.run(ts, bid, ask, windows, spec, f1.Variant(tp), trade_from=trade_from, in_gap=in_gap,
                 costs=cost_model.Costs(sc, times, weights), blocked=blocked, signal_bid=raw_bid, signal_ask=raw_ask)
    fp.write_reference(work, name, log, ts)  # type: ignore[arg-type]
    ea_inputs: dict[str, Any] = {
        "InpName": name, "InpDigits": digits, "InpContract": spec.contract_size, "InpLotStep": spec.lot_step, "InpLotMin": spec.lot_min,
        "InpLotMax": spec.lot_max, "InpLeverage": spec.leverage, "InpStartBalance": spec.start_balance, "InpRisk": spec.risk,
        "InpSMed": spec.s_med, "InpCostMult": spec.cost_mult, "InpLateMs": spec.late_ms, "InpMinMinutes": spec.min_minutes,
        "InpSpreadMult": sc.spread_mult, "InpTp": 0 if tp is None else int(tp), "InpTradeFromMsc": int(ts[trade_from]),
        "InpEndMsc": int(ts[-1]), "InpEndTicks": len(ts), "InpWindowsFile": f"{EA_DIR}\\{name}.windows.csv",
        "InpGapsFile": f"{EA_DIR}\\{name}.gaps.csv", "InpCommon": "true", "InpSlipPoints": sc.slip_points,
        "InpSlipSpreadMult": sc.slip_spread_mult, "InpCommissionPerLot": sc.commission_per_lot, "InpSwapLong": sc.swap_long,
        "InpSwapShort": sc.swap_short, "InpRolloversFile": f"{EA_DIR}\\{name}.rollovers.csv",
    } | policy_inputs
    meta: dict[str, Any] = {
        "name": name, "data": data, "tester_symbol": data.replace("-", "_"), "symbol": symbol, "digits": digits, "tp": tp_code(tp),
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
        decisions[d[6]] = decisions.get(d[6], 0) + 1
    exits: dict[str, int] = {}
    for e in log.events:
        if e[2] == "EXIT":
            exits[e[7]] = exits.get(e[7], 0) + 1
    print(f"{name}: ticks {len(ts):,}, days {len(log.days)} {decisions}, events {kinds}, exits {exits}, closed {len(log.costs)}, "
          f"gaps {len(gaps)}, refused {refused}")
    return log


def prepare(root: Path, catalog: Path, symbol: str, month: str, tp_text: str, cost: str, swap: str, work: Path, policy: str = "P0",
            warm: int = 1) -> f1.Log:
    """A real tier-B month. The month check comes first: nothing is read for a refused month."""
    if policy not in ("P0", "P1", "P2"):
        raise ValueError(f"policy {policy}: only P0, P1 and P2 are parity cases")
    if symbol not in CONTRACT:
        raise ValueError(f"unknown symbol {symbol}")
    if warm < 0:
        raise ValueError("warm-up months cannot be negative")
    months = w.assert_tier_b(months_back(month, warm))  # PermissionError before any tick file is opened
    from vektorix.backtest import trials  # heavy import (pyarrow) only after the guard

    tp = tp_variant(tp_text)
    sc = cost_model.scenario(cost, swap, symbol)
    data = f"{REAL_DATA_PREFIX}_{symbol}_{month}_w{warm}_x{round(sc.spread_mult * 10)}"
    name = f"F1_{symbol}_{month}_tp{tp_code(tp)}_{cost}_{swap}" + ("" if policy == "P0" else f"_{policy}")
    ts, bid, ask, digits = trials.load_ticks(root, symbol, months)
    import pyarrow.parquet as pq

    n_test = pq.read_metadata(root / symbol / f"{months[-1]}.parquet").num_rows  # the guarded, normalised month (audit L-12)
    raw_bid, raw_ask = bid, ask
    bid, ask = cost_model.stress_ticks(bid, ask, sc.spread_mult)  # new arrays: ``raw_bid`` stays the unstressed bid
    catalog_json = json.loads(catalog.read_text(encoding="utf-8"))
    windows = fw.build_days(months, w.holiday_closures(catalog_json, symbol), symbol)
    gaps = [(int(g["start_ms"]), int(g["end_ms"])) for g in catalog_json["gaps"] if g["symbol"] == symbol and g["kind"] in BLOCKING_GAP_KINDS
            and g["end_ms"] >= ts[0] and g["start_ms"] <= ts[-1]]
    gap_index = GapIndex.from_catalog(catalog_json, symbol)
    blocked = None
    if policy != "P0":
        flags = trials.load_flags(root, symbol, months)
        if len(flags) != len(ts):
            raise ValueError(f"{name}: {len(flags)} flags for {len(ts)} ticks")
        blocked = block_codes(policy, flags, ts, gap_index)
    spec = f1.Spec(digits=digits, contract_size=CONTRACT[symbol], s_med=f1.S_MED_FROZEN[symbol])
    return build_case(work, name, data, ts, bid, ask, digits, symbol, windows, tp, spec, len(ts) - n_test, gaps, gap_index.in_gap, sc,
                      blocked, {"month": month, "warm_months": warm, "months": months, "policy": policy, "cost": cost, "swap": swap,
                                "test_month_ticks": n_test}, raw_bid=raw_bid, raw_ask=raw_ask)


def load_scenario(text: str) -> Any:
    """``tests/fixtures/f1_scenarios.py`` is importable from the repository root, not from scripts/."""
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    mod = importlib.import_module("tests.fixtures.f1_scenarios")
    m = re.fullmatch(r"(rwx|rw)(\d+)(t[12])?", text)
    if m:
        tp = {"t1": 1.0, "t2": 2.0, None: None}[m.group(3)]
        if m.group(1) == "rwx":
            return mod.random_walk(int(m.group(2)), days=40, tp=tp, spec=mod.XAU, base=1_250_000, step=300, spread=160)
        return mod.random_walk(int(m.group(2)), tp=tp)
    if text not in mod.ALL:
        raise ValueError(f"unknown scenario {text}; expected one of {sorted(mod.ALL)} or rw<seed>[t1|t2] / rwx<seed>[t1|t2]")
    return mod.ALL[text]()


def synthetic(work: Path, scenario_text: str, cost: str = "BASE", swap: str = "SWAP0") -> f1.Log:
    sc_obj = load_scenario(scenario_text)
    symbol = "XAUUSD" if sc_obj.spec.digits == 3 else "EURUSD"
    cost_sc = cost_model.scenario(cost, swap, symbol)
    bid, ask = cost_model.stress_ticks(sc_obj.bid, sc_obj.ask, cost_sc.spread_mult)
    records = sc_obj.gap_records  # the catalogue records behind the fixture's ``in_gap``: the EA reads them from a file
    in_gap = GapIndex(records, "EURUSD").in_gap if records else sc_obj.in_gap
    gaps = [(int(r["start_ms"]), int(r["end_ms"])) for r in records if r["kind"] in BLOCKING_GAP_KINDS]
    stem = re.sub(r"[^A-Za-z0-9]", "", scenario_text)
    data = f"F1S_{stem}_x{round(cost_sc.spread_mult * 10)}"
    name = f"F1S_{stem}_{cost}_{swap}"
    tp = None if sc_obj.tp is None else Fraction(sc_obj.tp)
    log = build_case(work, name, data, sc_obj.ts, bid, ask, sc_obj.spec.digits, symbol, sc_obj.windows, tp, sc_obj.spec, sc_obj.trade_from,
                     gaps, in_gap, cost_sc, sc_obj.blocked, {"scenario_id": sc_obj.name, "synthetic": True}, raw_bid=sc_obj.bid, raw_ask=sc_obj.ask)
    unmet = [f"{key}: {got} != {want}" for key, want in sc_obj.expected_days.items()
             if (got := next(((r[6], r[7]) for r in log.days if r[0] == key), None)) != want]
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
