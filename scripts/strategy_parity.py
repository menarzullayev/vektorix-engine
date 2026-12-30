"""Execution parity of the four strategies on one real instrument-month, with a cost scenario. NOT a backtest.

  prepare CURATED_ROOT GAPS_CATALOG STRATEGY SYMBOL YYYY-MM TF VARIANT COST SWAP WORK_DIR [POLICY]
      writes the shared tick hand-over <data>.tk (once per symbol / month / warm-up / clock / spread stress) and, for
      the case <name>: <name>.gaps.csv, .rollovers.csv, .days.csv (Troika), .ref.bars.csv, .ref.events.csv,
      .ref.costs.csv and <name>.json
  nautilus WORK_DIR NAME
  compare WORK_DIR NAME MT5_OUT_DIR

STRATEGY: turtle | breakout | nr | troika.   TF: M15 | H1 | H4 | D1 (as registered for the strategy).
VARIANT : turtle v1; breakout tp1|tp2|tp3; nr e20h|e20c|einfh|einfc; troika d1tp1|d1tp3|h1tp1|h1tp3.
COST    : BASE | SS06A | SS06B.   SWAP: SWAP0 | SWAPCUR | SWAP2X   (COST_MODEL_SPEC section 8).
POLICY  : P0 (default) | P1 | P2 - the data policy of specification 7.6; the refused ticks are handed to the EA in
          <name>.policy.csv (time_msc, ordinal among ticks of that millisecond, code). P3 is not a parity case: it
          runs on a different tick set (duplicate rows removed).
The decision logs and the cost records (slippage points, swap weight, swap and commission money per closed position)
are compared; no profit, balance or performance figure is computed for output.
"""

from __future__ import annotations

import importlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest import costs as cost_model
from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest import trials
from vektorix.backtest.data_policy import BLOCKING_GAP_KINDS, GapIndex, block_codes

FRAME_MS = {"M15": 900_000, "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}
WARM_MONTHS = {("turtle", "H4"): 1, ("turtle", "D1"): 6, ("breakout", "H1"): 2, ("breakout", "M15"): 1,
               ("nr", "H1"): 3, ("nr", "M15"): 1, ("troika", "H1"): 1}
CONTRACT = {"EURUSD": 100_000.0, "GBPUSD": 100_000.0, "XAUUSD": 100.0}
EA = {"turtle": "Turtle_Parity", "breakout": "Breakout_Parity", "nr": "NR_Parity", "troika": "Troika_Parity"}
DAY = 86_400_000


def months_back(month: str, count: int) -> list[str]:
    y, m = (int(x) for x in month.split("-"))
    out = []
    for _ in range(count + 1):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1]


def load(root: Path, symbol: str, months: list[str]) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, int]:
    import pyarrow.parquet as pq

    parts, digits = [], 0
    for m in months:
        pf = pq.ParquetFile(root / symbol / f"{m}.parquet")
        digits = int((pf.schema_arrow.metadata or {})[b"vektorix.price_decimals"])
        t = pf.read(columns=["ts", "bid_i", "ask_i"])
        parts.append((t.column("ts").to_numpy().astype("datetime64[ms]").astype(np.int64),
                      t.column("bid_i").to_numpy().astype(np.int64), t.column("ask_i").to_numpy().astype(np.int64)))
    ts, bid, ask = (np.concatenate([p[k] for p in parts]) for k in range(3))
    return ts, bid, ask, digits, len(parts[-1][0])


def variant_of(strategy: str, code: str, ref: Any) -> tuple[Any, dict[str, Any]]:
    """The reference's Variant object (None for Turtle) and the EA inputs that select the same variant."""
    if strategy == "turtle":
        if code != "v1":
            raise ValueError("turtle has the single variant v1")
        return None, {}
    if strategy == "breakout":
        k = {"tp1": 1, "tp2": 2, "tp3": 3}[code]
        return ref.Variant(k), {"InpExitTarget": k}
    if strategy == "nr":
        expiry, close = {"e20h": (20, False), "e20c": (20, True), "einfh": (None, False), "einfc": (None, True)}[code]
        return ref.Variant(expiry, close), {"InpExpiryBars": expiry or 0, "InpCloseStop": "true" if close else "false"}
    method, k = {"d1tp1": ("D1", 1), "d1tp3": ("D1", 3), "h1tp1": ("H1", 1), "h1tp3": ("H1", 3)}[code]
    return ref.Variant(method, k), {"InpAdrMethod": method, "InpExitTp": k}


def call(mod: Any, strategy: str, clock: np.ndarray, utc: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame: int, spec: Any, variant: Any,
         trade_from: int, gap: Any, costs: cost_model.Costs, blocked: np.ndarray | None = None) -> Any:
    extra: dict[str, Any] = {} if blocked is None else {"blocked": blocked}  # P0 calls the modules exactly as before
    if strategy == "turtle":
        return mod.run(clock, utc, bid, ask, frame, spec, trade_from=trade_from, in_gap=gap, costs=costs, **extra)
    if strategy == "troika":
        return mod.run(clock, utc, bid, ask, mt.ny_close_server_ms_np(utc), variant, spec, trade_from=trade_from, in_gap=gap, costs=costs, **extra)
    return mod.run(clock, utc, bid, ask, frame, spec, variant, trade_from=trade_from, in_gap=gap, costs=costs, **extra)


def cell(v: Any) -> str:
    if isinstance(v, float):
        return "nan" if math.isnan(v) else f"{v:.6f}"
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    return str(v)


def write_log(work: Path, name: str, tag: str, log: Any, clock: np.ndarray) -> None:
    bars = ["#bars"] + [",".join(cell(v) for v in b) for b in log.bars]
    events = ["#events"] + [",".join([str(int(clock[e[0]])), *(cell(v) for v in e[2:])]) for e in log.events]
    cost_rows = ["#costs"] + [",".join([str(int(clock[c[0]])), *(cell(v) for v in c[1:])]) for c in log.costs]
    for kind, lines in (("bars", bars), ("events", events), ("costs", cost_rows)):
        (work / f"{name}.{tag}.{kind}.csv").write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")


def spec_of(ref: Any, strategy: str, symbol: str, digits: int) -> Any:
    if strategy == "troika":
        return ref.Spec(digits=digits, contract_size=CONTRACT[symbol], sl_buffer=0.20 if symbol == "XAUUSD" else 0.0002)
    return ref.Spec(digits=digits, contract_size=CONTRACT[symbol])


def to_clock(ms: int, ny: bool) -> int:
    return int(mt.ny_close_server_ms_np(np.array([ms]))[0]) if ny else int(ms)


def prepare(root: Path, catalog: Path, strategy: str, symbol: str, month: str, tf: str, code: str, cost: str, swap: str, work: Path,
            policy: str = "P0") -> None:
    if policy not in ("P0", "P1", "P2"):
        raise ValueError(f"policy {policy}: only P0, P1 and P2 are parity cases")
    ref = importlib.import_module(f"vektorix.backtest.{strategy}_reference")
    warm = WARM_MONTHS[(strategy, tf)]
    ny = strategy == "turtle" and tf == "D1"  # D1 bars close at 17:00 New York: the ticks are handed over on that clock
    sc = cost_model.scenario(cost, swap, symbol)
    data = f"SPD_{symbol}_{month}_w{warm}_{'NY' if ny else 'UTC'}_x{int(sc.spread_mult * 10)}"
    name = f"SP_{strategy}_{symbol}_{month}_{tf}_{code}_{cost}_{swap}" + ("" if policy == "P0" else f"_{policy}")
    utc, bid, ask, digits, n_test = load(root, symbol, months_back(month, warm))
    bid, ask = cost_model.stress_ticks(bid, ask, sc.spread_mult)
    clock = mt.ny_close_server_ms_np(utc) if ny else utc
    if (np.diff(clock) < 0).any():
        raise ValueError(f"{name}: the test clock goes backwards")
    work.mkdir(parents=True, exist_ok=True)
    if not (work / f"{data}.tk").is_file():
        entry = mt.write_tk(work / f"{data}.tk", clock, bid, ask, digits)
        (work / f"{data}.tk.json").write_text(json.dumps(entry), encoding="utf-8")
        np.save(work / f"{data}.utc.npy", utc)
    cat = json.loads(catalog.read_text(encoding="utf-8"))
    gaps = [(g["start_ms"], g["end_ms"]) for g in cat["gaps"] if g["symbol"] == symbol and g["kind"] in BLOCKING_GAP_KINDS
            and g["end_ms"] >= utc[0] and g["start_ms"] <= utc[-1]]
    (work / f"{name}.gaps.csv").write_text("start_msc,end_msc\n" + "".join(f"{to_clock(a, ny)},{to_clock(b, ny)}\n" for a, b in gaps),
                                           encoding="ascii", newline="\n")
    times, weights = cost_model.rollovers(int(utc[0]), int(utc[-1]))
    (work / f"{name}.rollovers.csv").write_text("rollover_msc,weight\n" + "".join(f"{to_clock(t, ny)},{w}\n" for t, w in zip(times, weights, strict=True)),
                                                encoding="ascii", newline="\n")
    costs = cost_model.Costs(sc, times, weights)
    variant, ea_inputs = variant_of(strategy, code, ref)
    trade_from = len(utc) - n_test
    gap_index = GapIndex.from_catalog(cat, symbol)
    blocked = None
    refused = 0
    if policy != "P0":
        flags = trials.load_flags(root, symbol, months_back(month, warm))
        if len(flags) != len(utc):
            raise ValueError(f"{name}: {len(flags)} flags for {len(utc)} ticks")
        blocked = block_codes(policy, flags, utc, gap_index)
        assert blocked is not None
        np.save(work / f"{name}.blocked.npy", blocked)
        idx = np.flatnonzero(blocked)
        refused = len(idx)
        starts = np.flatnonzero(np.diff(clock, prepend=clock[0] - 1) != 0)  # first tick of every distinct millisecond
        ordinal = idx - starts[np.searchsorted(starts, idx, side="right") - 1]
        (work / f"{name}.policy.csv").write_text(
            "time_msc,ordinal,code\n" + "".join(f"{int(clock[i])},{int(o)},{int(blocked[i])}\n" for i, o in zip(idx, ordinal, strict=True)),
            encoding="ascii", newline="\n")
        ea_policy = {"InpPolicyFile": f"turtle\\{name}.policy.csv"}
    else:
        ea_policy = {}
    log = call(ref, strategy, clock, utc, bid, ask, FRAME_MS[tf], spec_of(ref, strategy, symbol, digits), variant, trade_from,
               gap_index.in_gap, costs, blocked)
    write_log(work, name, "ref", log, clock)
    if strategy == "troika":
        day = mt.ny_close_server_ms_np(utc) // DAY
        first = np.flatnonzero(np.diff(day) > 0) + 1  # first tick of each new New-York day
        (work / f"{name}.days.csv").write_text("boundary_msc\n" + "".join(f"{int(utc[i])}\n" for i in first), encoding="ascii", newline="\n")
        ea_inputs |= {"InpDaysFile": f"turtle\\{name}.days.csv", "InpSlBufferPoints": 200 if symbol == "XAUUSD" else 20}
    ea_inputs |= {"InpSlipPoints": sc.slip_points, "InpSlipSpreadMult": sc.slip_spread_mult, "InpCommissionPerLot": sc.commission_per_lot,
                  "InpSwapLong": sc.swap_long, "InpSwapShort": sc.swap_short, "InpRolloversFile": f"turtle\\{name}.rollovers.csv"} | ea_policy

    def fmt(ms: int) -> str:
        return str(np.datetime64(int(ms) // DAY * DAY, "ms").astype("datetime64[D]")).replace("-", ".")

    meta = {"name": name, "data": data, "strategy": strategy, "symbol": symbol, "month": month, "tf": tf, "variant": code, "cost": cost, "swap": swap,
            "scenario": sc.name, "policy": policy, "policy_refused_ticks": refused, "ny_clock": ny, "ea": EA[strategy], "frame_sec": FRAME_MS[tf] // 1000, "digits": digits, "contract": CONTRACT[symbol],
            "ticks": len(utc), "test_month_ticks": n_test, "trade_from_msc": int(clock[trade_from]), "end_msc": int(clock[-1]),
            "from": fmt(clock[0]), "to": fmt(clock[-1] + 2 * DAY),  # K4: the tester drops the 23:59:59 ticks of the day before ToDate
             "blocking_gaps": len(gaps), "rollovers": len(times), "ea_inputs": ea_inputs,
            "catalog": str(catalog.resolve()), "ref_bars": len(log.bars), "ref_events": len(log.events), "ref_costs": len(log.costs)}
    (work / f"{name}.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    kinds: dict[str, int] = {}
    for e in log.events:
        kinds[e[2]] = kinds.get(e[2], 0) + 1
    nights = sum(c[3] for c in log.costs)
    print(f"{name}: ticks {len(utc):,}, bars {len(log.bars)}, events {kinds}, closed {len(log.costs)}, swap nights {nights}, gaps {len(gaps)}")


def nautilus(work: Path, name: str) -> None:
    meta = json.loads((work / f"{name}.json").read_text(encoding="utf-8"))
    strategy = meta["strategy"]
    ref = importlib.import_module(f"vektorix.backtest.{strategy}_reference")
    eng = importlib.import_module(f"vektorix.backtest.{strategy}_nautilus")
    clock, bid, ask = mt.read_tk(work / f"{meta['data']}.tk", meta["digits"])
    utc = np.load(work / f"{meta['data']}.utc.npy")
    cat = json.loads(Path(meta["catalog"]).read_text(encoding="utf-8"))
    variant, _ = variant_of(strategy, meta["variant"], ref)
    times, weights = cost_model.rollovers(int(utc[0]), int(utc[-1]))
    costs = cost_model.Costs(cost_model.scenario(meta["cost"], meta["swap"], meta["symbol"]), times, weights)
    blocked = np.load(work / f"{name}.blocked.npy") if meta.get("policy", "P0") != "P0" else None
    log = call(eng, strategy, clock, utc, bid, ask, meta["frame_sec"] * 1000, spec_of(ref, strategy, meta["symbol"], meta["digits"]), variant,
               meta["ticks"] - meta["test_month_ticks"], GapIndex.from_catalog(cat, meta["symbol"]).in_gap, costs, blocked)
    write_log(work, name, "nt", log, clock)
    print(f"{name}: nautilus bars {len(log.bars)}, events {len(log.events)}, costs {len(log.costs)}")


def read_csv(path: Path) -> list[list[str]] | None:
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


def diff_rows(ref: list[list[str]], got: list[list[str]], width: int | None) -> tuple[int, int, list[Any]]:
    ok_n = bad = 0
    first: list[Any] = []
    for k in range(max(len(ref), len(got))):
        x, y = (ref[k] if k < len(ref) else None), (got[k] if k < len(got) else None)
        if y is not None and width is not None:
            y = y[:width]
        ok = x is not None and y is not None and len(x) == len(y) and all(same(u, v) for u, v in zip(x, y, strict=True))
        ok_n, bad = ok_n + ok, bad + (not ok)
        if not ok and not first:
            first = [k, x, y]
    return ok_n, bad, first


def compare(work: Path, name: str, mt5_out: Path) -> None:
    ref = {k: read_csv(work / f"{name}.ref.{k}.csv") for k in ("bars", "events", "costs")}
    assert all(v is not None for v in ref.values())
    ref_e = ref["events"] or []
    out: dict[str, Any] = {"name": name, "reference": {k: len(v or []) for k, v in ref.items()}, "checks": []}
    width_e = len(ref_e[0]) if ref_e else None  # the EA appends a `deal_price` column (convention K1); it is reported separately
    for engine, src, suffix in (("nautilus", work, ".nt"), ("mt5", mt5_out, "")):
        for what in ("bars", "events", "costs"):
            got = read_csv(src / f"{name}{suffix}.{what}.csv")
            if got is None:
                out["checks"].append({"engine": engine, "what": what, "verdict": "BLOCKED", "note": "log file missing"})
                continue
            if what == "events" and any(len(r) > 1 and r[1] == "ERROR" for r in got):
                out["checks"].append({"engine": engine, "what": what, "verdict": "UNEXPLAINED", "note": "engine wrote an ERROR event",
                                      "first_difference": next(r for r in got if len(r) > 1 and r[1] == "ERROR")})
                continue
            ok_n, bad, first = diff_rows(ref[what] or [], got, width_e if what == "events" else None)
            check = {"engine": engine, "what": what, "rows_reference": len(ref[what] or []), "rows_engine": len(got), "rows_equal": ok_n,
                     "rows_different": bad, "verdict": "PASS" if bad == 0 else "UNEXPLAINED", "first_difference": first}
            if engine == "mt5" and what == "events" and width_e is not None:
                check["k1_tp_filled_beyond_level"] = len([r for r in got if len(r) > width_e and r[-1] not in ("", "0") and not same(r[3], r[-1])])
            out["checks"].append(check)
    (work / f"{name}.result.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for c in out["checks"]:
        print(f"{name} {c['engine']:8} {c['what']:6} {c['verdict']:11} equal {c.get('rows_equal', '-')} / {c.get('rows_reference', '-')}"
              + (f"  K1 {c['k1_tp_filled_beyond_level']}" if c.get("k1_tp_filled_beyond_level") else "")
              + (f"  first diff: {c['first_difference']}" if c.get("first_difference") else "") + (f"  {c['note']}" if c.get("note") else ""))


def main() -> None:
    cmd = sys.argv[1]
    if cmd == "prepare":
        root, catalog, strategy, symbol, month, tf, code, cost, swap, work = sys.argv[2:12]
        prepare(Path(root), Path(catalog), strategy, symbol, month, tf, code, cost, swap, Path(work), sys.argv[12] if len(sys.argv) > 12 else "P0")
    elif cmd == "nautilus":
        nautilus(Path(sys.argv[2]), sys.argv[3])
    elif cmd == "compare":
        compare(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
