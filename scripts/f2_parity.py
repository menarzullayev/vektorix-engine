"""F2 execution parity: the MT5 expert advisor (mql5/F2_Parity.mq5) against the engine-free reference. NOT a backtest.

  prepare ROOT CATALOG SYMBOL YYYY-MM K COST SWAP WORK [POLICY] [WARM_MONTHS]
      real tier-B month (the warm-up months before it feed the M20 history; 2016-01 .. 2017-03 only, refused BEFORE any
      tick file is opened). K: 0.5 | 1.0 | 1.5.   COST: BASE | SS06A | SS06B | V2S0 | V2S1.   SWAP: SWAP0 | SWAPCUR | SWAP2X.
      POLICY: P0 (default) | P1 | P2.  Writes, in WORK: the shared tick hand-over <data>.tk (once per symbol / month /
      warm-up / spread stress) and, per case <name>: .windows.csv, .gaps.csv, .rollovers.csv, [.policy.csv],
      .ref.days.csv, .ref.events.csv, .ref.costs.csv and <name>.json (the inputs of mt5/run_f2_parity.ps1).
  synthetic WORK SCENARIO [COST SWAP]
      one scenario of tests/fixtures/f2_scenarios.py written the same way: S-01 S-02 S-03-spring S-03-autumn S-04 S-05
      S-06 S-07 S-08-L S-08-S S-09 V-01 .. V-05 (v0.4: late exits, thin windows, gap after the entry, raw bid) rw<seed> (random walk, EURUSD scale) rwx<seed> (random walk, gold scale).
  compare WORK NAME MT5_OUT_DIR
      days / events / costs, row by row against the reference: PASS or UNEXPLAINED per table; plus the tick count the
      EA saw and the tester journal (real-tick integrity) when the journal copy exists.

v0.4 (A-3): the signal reads the RAW bid, the execution the stressed quotes. The EA only ever sees the stressed custom symbol,
so it recovers the raw bid of every tick itself: ``unstress_bid`` (``InpSpreadMult`` is the only extra input). The map
``s -> floor(mult * s + 0.5)`` is strictly increasing for ``mult >= 1``, so a stressed spread has exactly one raw spread and
the raw bid is ``bid' + floor((s' - s) / 2)``. ``build_case`` proves on every tick of every case that this inverse returns
the raw bid the reference used (refuses the case otherwise), and the ``days`` table (which logs the raw ``b0``, ``b1``,
window min / max) then compares the EA's recovery against the reference on every day.

Every table carries the decision log only: no profit, balance or performance figure is computed for output.
Exit code of ``compare``: 0 only when every table PASSes and the integrity checks hold.
"""

from __future__ import annotations

import importlib
import json
import math
import re
import sys
from collections.abc import Callable, Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f2_reference as f2
from vektorix.backtest import f2_windows as w
from vektorix.backtest import mt5_journal
from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest.data_policy import BLOCKING_GAP_KINDS, GapIndex, block_codes

CONTRACT = {"EURUSD": 100_000.0, "GBPUSD": 100_000.0, "XAUUSD": 100.0}
DAY = 86_400_000
CASE_NAME = re.compile(r"^[A-Za-z0-9_.\-]+$")
TABLES = ("days", "events", "costs")
EA_NAME = "F2_Parity"
EA_DIR = "f2"  # subfolder of the common files folder


def unstress_bid(bid: np.ndarray, ask: np.ndarray, mult: float) -> np.ndarray:
    """Inverse of ``costs.stress_ticks`` on the bid: the raw bid of every stressed tick (the algorithm of the EA, in numpy).

    Candidates ``floor(s' / mult) - 2 .. + 2`` for the raw spread ``s``; exactly one satisfies ``floor(mult * s + 0.5) == s'``
    (``ValueError`` otherwise: the ticks are not the output of ``stress_ticks``).
    """
    if mult == 1.0:
        return bid.astype(np.int64)
    b, a = bid.astype(np.int64), ask.astype(np.int64)
    stressed = a - b
    base = np.floor(stressed / mult).astype(np.int64)
    found = np.zeros(len(b), dtype=np.int64)
    raw_spread = np.zeros(len(b), dtype=np.int64)
    for off in range(-2, 3):
        cand = base + off
        hit = np.floor(mult * cand + 0.5).astype(np.int64) == stressed
        raw_spread = np.where(hit, cand, raw_spread)
        found += hit
    if (found != 1).any():
        i = int(np.flatnonzero(found != 1)[0])
        raise ValueError(f"tick {i}: stressed spread {int(stressed[i])} has {int(found[i])} raw spreads for multiplier {mult}")
    return b + (stressed - raw_spread) // 2  # numpy floors, like ``stress_ticks``


def months_back(month: str, count: int) -> list[str]:
    """``count`` months before ``month`` and the month itself, oldest first."""
    y, m = (int(x) for x in month.split("-"))
    out = []
    for _ in range(count + 1):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1]


def k_fraction(text: str) -> Fraction:
    k = Fraction(text)
    if k not in f2.K_VALUES:
        raise ValueError(f"k must be one of 0.5, 1.0, 1.5, got {text}")
    return k


def k_code(k: Fraction) -> str:
    return f"{int(k * 10):02d}"


def cell(v: Any) -> str:
    if isinstance(v, float):
        return "nan" if math.isnan(v) else f"{v:.6f}"
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    return str(v)


def write_text(path: Path, lines: Sequence[str]) -> None:
    path.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")


def write_reference(work: Path, name: str, log: f2.Log, ts: np.ndarray) -> None:
    """The reference log in the column layout of the EA files (tick indices become the tick times)."""
    days = ["#days"] + [",".join(cell(v) for v in row) for row in log.days]
    events = ["#events"] + [",".join([str(int(e[1])), *(cell(v) for v in e[2:])]) for e in log.events]
    costs = ["#costs"] + [",".join([str(int(ts[c[0]])), *(cell(v) for v in c[1:])]) for c in log.costs]
    for kind, lines in zip(TABLES, (days, events, costs), strict=True):
        write_text(work / f"{name}.ref.{kind}.csv", lines)


def policy_lines(blocked: np.ndarray, clock: np.ndarray) -> list[str]:
    """``time_msc,ordinal,code`` of every refused tick; ``ordinal`` = position among the ticks of that millisecond."""
    idx = np.flatnonzero(blocked)
    starts = np.flatnonzero(np.diff(clock, prepend=clock[0] - 1) != 0)  # first tick of every distinct millisecond
    ordinal = idx - starts[np.searchsorted(starts, idx, side="right") - 1]
    return ["time_msc,ordinal,code"] + [f"{int(clock[i])},{int(o)},{int(blocked[i])}" for i, o in zip(idx, ordinal, strict=True)]


def tester_date(ms: int) -> str:
    return str(np.datetime64(int(ms) // DAY * DAY, "ms").astype("datetime64[D]")).replace("-", ".")


def validate_name(name: str) -> str:
    if not CASE_NAME.match(name):
        raise ValueError(f"bad case name {name!r}")
    return name


def tk_is_current(path: Path, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int) -> bool:
    """True when ``path`` already holds exactly these ticks (a hand-over file is shared by name, never trusted by name alone)."""
    if not path.is_file() or path.stat().st_size != len(ts) * mt.TK_RECORD_BYTES:
        return False
    r_ts, r_bid, r_ask = mt.read_tk(path, digits)
    return bool(np.array_equal(r_ts, ts) and np.array_equal(r_bid, bid) and np.array_equal(r_ask, ask))


def build_case(work: Path, name: str, data: str, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int, symbol: str,
               windows: Sequence[w.Day], k: Fraction, spec: f2.Spec, trade_from: int, gaps: Sequence[tuple[int, int]],
               in_gap: Callable[[int, int], bool] | None, sc: cost_model.Scenario, blocked: np.ndarray | None,
               extra_meta: dict[str, Any] | None = None, *, raw_bid: np.ndarray | None = None) -> f2.Log:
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
    recover = sc.spread_mult != 1.0 or raw_bid is not None  # the EA must be able to recover the raw bid from the stressed ticks
    if recover and not np.array_equal(unstress_bid(bid, ask, sc.spread_mult), bid if raw_bid is None else raw_bid):
        raise ValueError(f"{name}: the raw bid cannot be recovered from the stressed ticks with multiplier {sc.spread_mult}")
    work.mkdir(parents=True, exist_ok=True)
    if not tk_is_current(work / f"{data}.tk", ts, bid, ask, digits):
        entry = mt.write_tk(work / f"{data}.tk", ts, bid, ask, digits)
        (work / f"{data}.tk.json").write_text(json.dumps(entry), encoding="utf-8")
        (work / f"{data}.imported").unlink(missing_ok=True)  # the custom symbol must be imported again
    w.write_csv(windows, work / f"{name}.windows.csv")
    write_text(work / f"{name}.gaps.csv", ["start_msc,end_msc", *(f"{a},{b}" for a, b in gaps)])
    times, weights = cost_model.rollovers(int(ts[0]), int(ts[-1]))
    write_text(work / f"{name}.rollovers.csv", ["rollover_msc,weight", *(f"{t},{wt}" for t, wt in zip(times, weights, strict=True))])
    refused = 0
    policy_inputs: dict[str, Any] = {}
    if blocked is not None:
        if len(blocked) != len(ts):
            raise ValueError(f"{name}: {len(blocked)} policy codes for {len(ts)} ticks")
        lines = policy_lines(blocked, ts)
        refused = len(lines) - 1
        write_text(work / f"{name}.policy.csv", lines)
        policy_inputs = {"InpPolicyFile": f"{EA_DIR}\\{name}.policy.csv"}
    log = f2.run(ts, bid, ask, windows, spec, f2.Variant(k), trade_from=trade_from, in_gap=in_gap,
                 costs=cost_model.Costs(sc, times, weights), blocked=blocked, signal_bid=raw_bid)
    write_reference(work, name, log, ts)
    ea_inputs: dict[str, Any] = {
        "InpName": name, "InpDigits": digits, "InpContract": spec.contract_size, "InpLotStep": spec.lot_step, "InpLotMin": spec.lot_min,
        "InpLotMax": spec.lot_max, "InpLeverage": spec.leverage, "InpStartBalance": spec.start_balance, "InpRisk": spec.risk,
        "InpSMed": spec.s_med, "InpCostMult": spec.cost_mult, "InpLateMs": spec.late_ms, "InpM20Days": spec.m20_days,
        "InpMinMinutes": spec.min_minutes, "InpSpreadMult": sc.spread_mult, "InpKNum": k.numerator, "InpKDen": k.denominator, "InpTradeFromMsc": int(ts[trade_from]), "InpEndMsc": int(ts[-1]), "InpEndTicks": len(ts),
        "InpWindowsFile": f"{EA_DIR}\\{name}.windows.csv", "InpGapsFile": f"{EA_DIR}\\{name}.gaps.csv", "InpCommon": "true",
        "InpSlipPoints": sc.slip_points, "InpSlipSpreadMult": sc.slip_spread_mult, "InpCommissionPerLot": sc.commission_per_lot,
        "InpSwapLong": sc.swap_long, "InpSwapShort": sc.swap_short, "InpRolloversFile": f"{EA_DIR}\\{name}.rollovers.csv",
    } | policy_inputs
    meta: dict[str, Any] = {
        "name": name, "data": data, "tester_symbol": data.replace("-", "_"), "symbol": symbol, "digits": digits, "k": str(k),
        "scenario": sc.name, "ea": EA_NAME, "ticks": len(ts), "trade_from_index": trade_from, "trade_from_msc": int(ts[trade_from]),
        "end_msc": int(ts[-1]), "from": tester_date(int(ts[0])), "to": tester_date(int(ts[-1]) + 2 * DAY),  # K4: one day longer
        "days": len(windows), "blocking_gaps": len(gaps), "rollovers": len(times), "policy_refused_ticks": refused,
        "ea_inputs": ea_inputs, "ref_days": len(log.days), "ref_events": len(log.events), "ref_costs": len(log.costs),
    } | (extra_meta or {})
    (work / f"{name}.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    kinds: dict[str, int] = {}
    for e in log.events:
        kinds[e[2]] = kinds.get(e[2], 0) + 1
    decisions: dict[str, int] = {}
    for d in log.days:
        decisions[d[10]] = decisions.get(d[10], 0) + 1
    print(f"{name}: ticks {len(ts):,}, days {len(log.days)} {decisions}, events {kinds}, closed {len(log.costs)}, gaps {len(gaps)}, "
          f"refused {refused}")
    return log


def prepare(root: Path, catalog: Path, symbol: str, month: str, k_text: str, cost: str, swap: str, work: Path, policy: str = "P0",
            warm: int = 1) -> f2.Log:
    """A real tier-B month. The month check comes first: nothing is read for a refused month."""
    if policy not in ("P0", "P1", "P2"):
        raise ValueError(f"policy {policy}: only P0, P1 and P2 are parity cases")
    if symbol not in CONTRACT:
        raise ValueError(f"unknown symbol {symbol}")
    if warm < 1:
        raise ValueError("at least one warm-up month is needed for the 20 day history")
    months = w.assert_tier_b(months_back(month, warm))  # PermissionError before any tick file is opened
    from vektorix.backtest import trials  # heavy import (pyarrow) only after the guard

    k = k_fraction(k_text)
    sc = cost_model.scenario(cost, swap, symbol)
    data = f"F2D_{symbol}_{month}_w{warm}_x{round(sc.spread_mult * 10)}"
    name = f"F2_{symbol}_{month}_k{k_code(k)}_{cost}_{swap}" + ("" if policy == "P0" else f"_{policy}")
    ts, bid, ask, digits = trials.load_ticks(root, symbol, months)
    import pyarrow.parquet as pq

    n_test = pq.read_metadata(root / symbol / f"{month}.parquet").num_rows
    raw_bid = bid
    bid, ask = cost_model.stress_ticks(bid, ask, sc.spread_mult)  # new arrays: ``raw_bid`` stays the unstressed bid (A-3)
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
    spec = f2.Spec(digits=digits, contract_size=CONTRACT[symbol], s_med=f2.S_MED_FROZEN[symbol])
    return build_case(work, name, data, ts, bid, ask, digits, symbol, windows, k, spec, len(ts) - n_test, gaps, gap_index.in_gap, sc, blocked,
                      {"month": month, "warm_months": warm, "months": months, "policy": policy, "cost": cost, "swap": swap,
                       "test_month_ticks": n_test}, raw_bid=raw_bid)


def load_scenario(text: str) -> Any:
    """``tests/fixtures/f2_scenarios.py`` is importable from the repository root, not from scripts/."""
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    mod = importlib.import_module("tests.fixtures.f2_scenarios")
    if text.startswith("rwx"):
        return mod.random_walk(int(text[3:]), days=70, spec=mod.XAU, base=1_250_000, step=300, spread=160)
    if text.startswith("rw"):
        return mod.random_walk(int(text[2:]))
    if text not in mod.ALL:
        raise ValueError(f"unknown scenario {text}; expected one of {sorted(mod.ALL)} or rw<seed> / rwx<seed>")
    return mod.ALL[text]()


def synthetic(work: Path, scenario_text: str, cost: str = "BASE", swap: str = "SWAP0") -> f2.Log:
    sc_obj = load_scenario(scenario_text)
    symbol = "XAUUSD" if sc_obj.spec.digits == 3 else "EURUSD"
    cost_sc = cost_model.scenario(cost, swap, symbol)
    bid, ask = cost_model.stress_ticks(sc_obj.bid, sc_obj.ask, cost_sc.spread_mult)
    records = sc_obj.gap_records  # the catalogue records behind the fixture's ``in_gap``: the EA reads them from a file
    in_gap = GapIndex(records, "EURUSD").in_gap if records else sc_obj.in_gap
    gaps = [(int(r["start_ms"]), int(r["end_ms"])) for r in records if r["kind"] in BLOCKING_GAP_KINDS]
    stem = re.sub(r"[^A-Za-z0-9]", "", scenario_text)
    data = f"F2S_{stem}_x{round(cost_sc.spread_mult * 10)}"
    name = f"F2S_{stem}_{cost}_{swap}"
    log = build_case(work, name, data, sc_obj.ts, bid, ask, sc_obj.spec.digits, symbol, sc_obj.windows, k_fraction(str(sc_obj.k)), sc_obj.spec,
                     sc_obj.trade_from, gaps, in_gap, cost_sc, sc_obj.blocked, {"scenario_id": sc_obj.name, "synthetic": True},
                     raw_bid=sc_obj.bid)
    unmet = [f"{key}: {got} != {want}" for key, want in sc_obj.expected_days.items()
             if (got := next(((r[10], r[11]) for r in log.days if r[0] == key), None)) != want]
    if unmet:
        print(f"WARNING {name}: the reference differs from the hand-made expectation of the fixture: {unmet}")
    return log


# --------------------------------------------------------------------------------------------------------------------
# comparison
# --------------------------------------------------------------------------------------------------------------------


def read_csv(path: Path) -> list[list[str]] | None:
    """Rows after the header line; ``None`` when the file does not exist. UTF-16 files are decoded."""
    if not path.is_file():
        return None
    raw = path.read_bytes()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("ascii", "replace")
    return [line.split(",") for line in text.replace("\r", "").strip("\n").split("\n")[1:] if line != ""]


def same(u: str, v: str) -> bool:
    if u == v:
        return True
    if "." in u or "." in v or "nan" in (u, v):  # a float field: compare as numbers
        try:
            a, b = float(u), float(v)
        except ValueError:
            return False
        return (math.isnan(a) and math.isnan(b)) or abs(a - b) <= 1e-6
    return False


def diff_rows(ref: list[list[str]], got: list[list[str]]) -> tuple[int, int, list[Any]]:
    """Rows equal, rows different (a missing or extra row counts), and the first difference ``[row, ref, got]``."""
    ok_n = bad = 0
    first: list[Any] = []
    for k in range(max(len(ref), len(got))):
        x, y = (ref[k] if k < len(ref) else None), (got[k] if k < len(got) else None)
        ok = x is not None and y is not None and len(x) == len(y) and all(same(u, v) for u, v in zip(x, y, strict=True))
        ok_n, bad = ok_n + ok, bad + (not ok)
        if not ok and not first:
            first = [k, x, y]
    return ok_n, bad, first


def compare_table(ref: list[list[str]], got: list[list[str]] | None, what: str) -> dict[str, Any]:
    if got is None:
        return {"what": what, "verdict": "BLOCKED", "note": "log file missing"}
    errors = [r for r in got if what == "events" and len(r) > 1 and r[1] == "ERROR"]
    if errors:
        return {"what": what, "verdict": "UNEXPLAINED", "note": "the EA wrote an ERROR event", "first_difference": errors[0]}
    ok_n, bad, first = diff_rows(ref, got)
    return {"what": what, "rows_reference": len(ref), "rows_ea": len(got), "rows_equal": ok_n, "rows_different": bad,
            "verdict": "PASS" if bad == 0 else "UNEXPLAINED", "first_difference": first}


def check_integrity(meta: dict[str, Any], mt5_out: Path, name: str) -> dict[str, Any]:
    """Tick count seen by the EA, end flag, and the tester journal (VALIDATION_PLAN 14.1)."""
    out: dict[str, Any] = {"what": "integrity", "problems": []}
    problems: list[str] = out["problems"]
    rows = read_csv(mt5_out / f"{name}.meta.csv")
    if rows is None:
        problems.append("EA meta file missing")
    else:
        values = {r[0]: r[1] for r in rows if len(r) == 2}
        out["ticks_seen"] = int(values.get("ticks_seen", -1))
        if out["ticks_seen"] != meta["ticks"]:
            problems.append(f"the EA saw {out['ticks_seen']} ticks, expected {meta['ticks']}")
        if values.get("end_reached") != "1":
            problems.append("the EA did not reach the last tick")
        if values.get("errors") != "0":
            problems.append(f"the EA wrote {values.get('errors')} ERROR event(s)")
        if values.get("day_rows") != str(meta["days"]):
            problems.append(f"{values.get('day_rows')} days rows, expected {meta['days']}")
    journal = mt5_out / f"{name}.journal.log"
    if journal.is_file():
        chk = mt5_journal.check_journal_file(journal, meta["tester_symbol"], expected_ticks=meta["ticks"])
        out["journal"] = {"ticks_delivered": chk.ticks_delivered, "bars_generated": chk.bars_generated, "bad_lines": len(chk.bad_lines),
                          "real_ticks_begin": str(chk.real_ticks_begin)}
        problems.extend(f"journal: {p}" for p in chk.problems)
    else:
        problems.append("journal copy missing")
    out["verdict"] = "PASS" if not problems else "UNEXPLAINED"
    return out


def compare(work: Path, name: str, mt5_out: Path) -> dict[str, Any]:
    meta = json.loads((work / f"{name}.json").read_text(encoding="utf-8"))
    checks: list[dict[str, Any]] = []
    for what in TABLES:
        ref = read_csv(work / f"{name}.ref.{what}.csv")
        if ref is None:
            raise FileNotFoundError(f"reference log of {name} ({what}) is missing: run prepare first")
        checks.append(compare_table(ref, read_csv(mt5_out / f"{name}.{what}.csv"), what))
    checks.append(check_integrity(meta, mt5_out, name))
    result = {"name": name, "checks": checks, "verdict": "PASS" if all(c["verdict"] == "PASS" for c in checks) else "UNEXPLAINED"}
    (work / f"{name}.result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def print_result(result: dict[str, Any]) -> None:
    for c in result["checks"]:
        extra = f"  equal {c['rows_equal']} / {c['rows_reference']} (ea {c['rows_ea']})" if "rows_equal" in c else ""
        extra += f"  first diff: {c['first_difference']}" if c.get("first_difference") else ""
        extra += f"  {c['note']}" if c.get("note") else ""
        extra += f"  {c['problems']}" if c.get("problems") else ""
        extra += f"  ticks {c['ticks_seen']}" if "ticks_seen" in c else ""
        print(f"{result['name']} {c['what']:9} {c['verdict']:11}{extra}")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        raise SystemExit(__doc__)
    cmd = args[0]
    if cmd == "prepare" and len(args) >= 9:
        root, catalog, symbol, month, k, cost, swap, work = args[1:9]
        prepare(Path(root), Path(catalog), symbol, month, k, cost, swap, Path(work), args[9] if len(args) > 9 else "P0",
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
