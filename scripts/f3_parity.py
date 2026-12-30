"""F3 execution parity: the MT5 expert advisor (mql5/F3_Parity.mq5) against the engine-free reference. NOT a backtest.

  prepare ROOT CATALOG SYMBOL YYYY-MM M COST SWAP WORK [POLICY] [WARM_MONTHS]
      real tier-B month (the warm-up months before it feed the 20 session ranges; 2016-01 .. 2017-03 only, refused BEFORE any
      tick file is opened). M: 1.0 | 1.5 | 2.0.   COST: BASE | SS06A | SS06B | V2S0 | V2S1.   SWAP: SWAP0 | SWAPCUR | SWAP2X.
      POLICY: P0 (default) | P1 | P2.  Writes, in WORK, the shared tick hand-over <data>.tk (the file of the F2 parity of the
      same symbol / month / warm-up / spread stress, reused when it already holds exactly these ticks) and, per case <name>:
      .windows.csv (the F2 day table), .gaps.csv, .rollovers.csv, [.policy.csv], .ref.days.csv, .ref.events.csv,
      .ref.costs.csv and <name>.json (the inputs of mt5/run_f3_parity.ps1).
  synthetic WORK SCENARIO [COST SWAP]
      one scenario of tests/fixtures/f3_scenarios.py: G-01 G-01-M15 G-01-M20 G-02 G-03 G-04 G-04-M20 G-05 G-06 G-07 G-08 G-09,
      rw<seed>[m15|m20] (random walk, EURUSD scale), rwx<seed>[m15|m20] (gold scale).
  compare WORK NAME MT5_OUT_DIR
      as f2_parity / f1_parity (shared code): days / events / costs row by row, tick count, tester journal.

The signal reads the RAW bid, the execution the stressed quotes (A-3); the EA recovers the raw bid of every tick itself. The
target O is a limit order booked AT O without slippage; a better tester fill is counted by the EA (``tp_price_improved``).
No profit, balance or performance figure is computed for output. Exit code of ``compare``: 0 only when everything PASSes.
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
from vektorix.backtest import f2_windows as w
from vektorix.backtest import f3_reference as f3
from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest.data_policy import BLOCKING_GAP_KINDS, GapIndex, block_codes

CONTRACT = fp.CONTRACT
TABLES = fp.TABLES
EA_NAME = "F3_Parity"
EA_DIR = "f3"  # subfolder of the common files folder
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

M_TEXT = {"1.0": Fraction(1), "1.5": Fraction(3, 2), "2.0": Fraction(2)}


def m_fraction(text: str) -> Fraction:
    if text not in M_TEXT:
        raise ValueError(f"m must be one of 1.0, 1.5, 2.0, got {text}")
    return M_TEXT[text]


def m_code(m: Fraction) -> str:
    return f"{int(m * 10):02d}"


def build_case(work: Path, name: str, data: str, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int, symbol: str,
               windows: Sequence[w.Day], m: Fraction, spec: f3.Spec, trade_from: int, gaps: Sequence[tuple[int, int]],
               in_gap: Callable[[int, int], bool] | None, sc: cost_model.Scenario, blocked: np.ndarray | None,
               extra_meta: dict[str, Any] | None = None, *, raw_bid: np.ndarray | None = None) -> f3.Log:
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
    w.write_csv(windows, work / f"{name}.windows.csv")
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
    log = f3.run(ts, bid, ask, windows, spec, f3.Variant(m), trade_from=trade_from, in_gap=in_gap,
                 costs=cost_model.Costs(sc, times, weights), blocked=blocked, signal_bid=raw_bid)
    fp.write_reference(work, name, log, ts)  # type: ignore[arg-type]
    ea_inputs: dict[str, Any] = {
        "InpName": name, "InpDigits": digits, "InpContract": spec.contract_size, "InpLotStep": spec.lot_step, "InpLotMin": spec.lot_min,
        "InpLotMax": spec.lot_max, "InpLeverage": spec.leverage, "InpStartBalance": spec.start_balance, "InpRisk": spec.risk,
        "InpSMed": spec.s_med, "InpCostMult": spec.cost_mult, "InpLateMs": spec.late_ms, "InpMinMinutes": spec.min_minutes,
        "InpM20Days": f3.M20_DAYS, "InpSpreadMult": sc.spread_mult, "InpMNum": m.numerator, "InpMDen": m.denominator, "InpTradeFromMsc": int(ts[trade_from]),
        "InpEndMsc": int(ts[-1]), "InpEndTicks": len(ts), "InpWindowsFile": f"{EA_DIR}\\{name}.windows.csv",
        "InpGapsFile": f"{EA_DIR}\\{name}.gaps.csv", "InpCommon": "true", "InpSlipPoints": sc.slip_points,
        "InpSlipSpreadMult": sc.slip_spread_mult, "InpCommissionPerLot": sc.commission_per_lot, "InpSwapLong": sc.swap_long,
        "InpSwapShort": sc.swap_short, "InpRolloversFile": f"{EA_DIR}\\{name}.rollovers.csv",
    } | policy_inputs
    meta: dict[str, Any] = {
        "name": name, "data": data, "tester_symbol": data.replace("-", "_"), "symbol": symbol, "digits": digits, "m": str(m),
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
        decisions[d[9]] = decisions.get(d[9], 0) + 1
    exits: dict[str, int] = {}
    for e in log.events:
        if e[2] == "EXIT":
            exits[e[7]] = exits.get(e[7], 0) + 1
    print(f"{name}: ticks {len(ts):,}, days {len(log.days)} {decisions}, events {kinds}, exits {exits}, closed {len(log.costs)}, "
          f"gaps {len(gaps)}, refused {refused}")
    return log


def prepare(root: Path, catalog: Path, symbol: str, month: str, m_text: str, cost: str, swap: str, work: Path, policy: str = "P0",
            warm: int = 1) -> f3.Log:
    """A real tier-B month. The month check comes first: nothing is read for a refused month."""
    if policy not in ("P0", "P1", "P2"):
        raise ValueError(f"policy {policy}: only P0, P1 and P2 are parity cases")
    if symbol not in CONTRACT:
        raise ValueError(f"unknown symbol {symbol}")
    if warm < 1:
        raise ValueError("at least one warm-up month is needed for the 20 session ranges")
    months = w.assert_tier_b(months_back(month, warm))  # PermissionError before any tick file is opened
    from vektorix.backtest import trials  # heavy import (pyarrow) only after the guard

    m = m_fraction(m_text)
    sc = cost_model.scenario(cost, swap, symbol)
    data = f"{REAL_DATA_PREFIX}_{symbol}_{month}_w{warm}_x{round(sc.spread_mult * 10)}"
    name = f"F3_{symbol}_{month}_m{m_code(m)}_{cost}_{swap}" + ("" if policy == "P0" else f"_{policy}")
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
    spec = f3.make_spec(digits, CONTRACT[symbol], f3.S_MED_FROZEN[symbol])
    return build_case(work, name, data, ts, bid, ask, digits, symbol, windows, m, spec, len(ts) - n_test, gaps, gap_index.in_gap, sc,
                      blocked, {"month": month, "warm_months": warm, "months": months, "policy": policy, "cost": cost, "swap": swap,
                                "test_month_ticks": n_test}, raw_bid=raw_bid)


def load_scenario(text: str) -> Any:
    """``tests/fixtures/f3_scenarios.py`` is importable from the repository root, not from scripts/."""
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    mod = importlib.import_module("tests.fixtures.f3_scenarios")
    mtch = re.fullmatch(r"(rwx|rw)(\d+)(m15|m20)?", text)
    if mtch:
        mm = {"m15": 1.5, "m20": 2.0, None: 1.0}[mtch.group(3)]
        if mtch.group(1) == "rwx":
            return mod.random_walk(int(mtch.group(2)), days=100, m=mm, spec=mod.XAU, base=1_250_000, step=300, spread=160)
        return mod.random_walk(int(mtch.group(2)), m=mm)
    if text not in mod.ALL:
        raise ValueError(f"unknown scenario {text}; expected one of {sorted(mod.ALL)} or rw<seed>[m15|m20] / rwx<seed>[m15|m20]")
    return mod.ALL[text]()


def synthetic(work: Path, scenario_text: str, cost: str = "BASE", swap: str = "SWAP0") -> f3.Log:
    sc_obj = load_scenario(scenario_text)
    symbol = "XAUUSD" if sc_obj.spec.digits == 3 else "EURUSD"
    cost_sc = cost_model.scenario(cost, swap, symbol)
    bid, ask = cost_model.stress_ticks(sc_obj.bid, sc_obj.ask, cost_sc.spread_mult)
    records = sc_obj.gap_records  # the catalogue records behind the fixture's ``in_gap``: the EA reads them from a file
    in_gap = GapIndex(records, "EURUSD").in_gap if records else sc_obj.in_gap
    gaps = [(int(r["start_ms"]), int(r["end_ms"])) for r in records if r["kind"] in BLOCKING_GAP_KINDS]
    stem = re.sub(r"[^A-Za-z0-9]", "", scenario_text)
    data = f"F3S_{stem}_x{round(cost_sc.spread_mult * 10)}"
    name = f"F3S_{stem}_{cost}_{swap}"
    mm = Fraction(sc_obj.m)
    log = build_case(work, name, data, sc_obj.ts, bid, ask, sc_obj.spec.digits, symbol, sc_obj.windows, mm, sc_obj.spec, sc_obj.trade_from,
                     gaps, in_gap, cost_sc, sc_obj.blocked, {"scenario_id": sc_obj.name, "synthetic": True}, raw_bid=sc_obj.bid)
    unmet = [f"{key}: {got} != {want}" for key, want in sc_obj.expected_days.items()
             if (got := next(((r[9], r[10]) for r in log.days if r[0] == key), None)) != want]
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
