"""Turtle 20/10 execution parity on one real instrument-month (research/TURTLE_PARITY_PLAN.md). NOT a backtest.

  prepare CURATED_ROOT GAPS_CATALOG SYMBOL YYYY-MM H4|D1 WORK_DIR
      concatenates the warm-up months and the test month, moves the ticks to the NY-close clock for D1, writes
      WORK_DIR/<name>.tk (MT5 hand-over), <name>.gaps.csv, <name>.ref.bars.csv, <name>.ref.events.csv, <name>.json
  nautilus WORK_DIR NAME
      runs the Nautilus strategy on the same ticks, writes <name>.nt.bars.csv and <name>.nt.events.csv
  compare WORK_DIR NAME MT5_OUT_DIR
      compares the three logs field by field and writes <name>.result.json (counts and first differences only)

Costs are zero. No profit, balance or performance figure is computed for output, printed or stored.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest import turtle_reference as tr
from vektorix.backtest.data_policy import BLOCKING_GAP_KINDS, GapIndex
from vektorix.backtest.tick_bars import D1_MS, H4_MS

FRAMES = {"H4": (H4_MS, 1, False), "D1": (D1_MS, 6, True)}  # frame, warm-up months, NY-close clock
CONTRACT = {"EURUSD": 100_000.0, "GBPUSD": 100_000.0, "XAUUSD": 100.0}
BAR_COLS = "open_msc,o,h,l,c,dhe,dle,dhx,dlx,atr,sig"
EVENT_COLS = "time_msc,kind,side,price,stop,steps,reason"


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


def write_log(work: Path, name: str, tag: str, log: tr.Log, clock: np.ndarray) -> None:
    bars = [BAR_COLS] + [",".join([str(b[0]), *(str(v) for v in b[1:9]), "nan" if math.isnan(b[9]) else f"{b[9]:.6f}", b[10]]) for b in log.bars]
    events = [EVENT_COLS] + [f"{int(clock[e[0]])},{e[2]},{e[3]},{e[4]},{e[5]},{e[6]},{e[7]}" for e in log.events]
    (work / f"{name}.{tag}.bars.csv").write_text("\n".join(bars) + "\n", encoding="ascii", newline="\n")
    (work / f"{name}.{tag}.events.csv").write_text("\n".join(events) + "\n", encoding="ascii", newline="\n")


def arrays(work: Path, name: str) -> tuple[dict[str, Any], np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    meta = json.loads((work / f"{name}.json").read_text(encoding="utf-8"))
    clock, bid, ask = mt.read_tk(work / f"{name}.tk", meta["digits"])
    utc = np.load(work / f"{name}.utc.npy")
    return meta, clock, utc, bid, ask


def prepare(root: Path, catalog: Path, symbol: str, month: str, tf: str, work: Path) -> None:
    frame, warm, ny = FRAMES[tf]
    name = f"TP_{symbol}_{month}_{tf}"
    utc, bid, ask, digits, n_test = load(root, symbol, months_back(month, warm))
    clock = mt.ny_close_server_ms_np(utc) if ny else utc
    if (np.diff(clock) < 0).any():
        raise ValueError(f"{name}: the test clock goes backwards (a tick inside the repeated DST hour)")
    work.mkdir(parents=True, exist_ok=True)
    entry = mt.write_tk(work / f"{name}.tk", clock, bid, ask, digits)
    np.save(work / f"{name}.utc.npy", utc)
    cat = json.loads(catalog.read_text(encoding="utf-8"))
    gaps = [(g["start_ms"], g["end_ms"]) for g in cat["gaps"] if g["symbol"] == symbol and g["kind"] in BLOCKING_GAP_KINDS
            and g["end_ms"] >= utc[0] and g["start_ms"] <= utc[-1]]

    def conv(v: int) -> int:
        return int(mt.ny_close_server_ms_np(np.array([v]))[0]) if ny else int(v)

    (work / f"{name}.gaps.csv").write_text("start_msc,end_msc\n" + "".join(f"{conv(a)},{conv(b)}\n" for a, b in gaps), encoding="ascii", newline="\n")
    trade_from = len(utc) - n_test
    spec = tr.Spec(digits=digits, contract_size=CONTRACT[symbol])
    log = tr.run(clock, utc, bid, ask, frame, spec, trade_from=trade_from, in_gap=GapIndex.from_catalog(cat, symbol).in_gap)
    write_log(work, name, "ref", log, clock)
    day = 86_400_000

    def fmt(ms: int) -> str:
        return str(np.datetime64(int(ms) // day * day, "ms").astype("datetime64[D]")).replace("-", ".")

    meta = {"name": name, "symbol": symbol, "month": month, "tf": tf, "frame_sec": frame // 1000, "digits": digits, "contract": CONTRACT[symbol],
            "clock": "NY-close" if ny else "UTC", "months": months_back(month, warm), "ticks": len(utc), "test_month_ticks": n_test,
            "trade_from_msc": int(clock[trade_from]), "end_msc": int(clock[-1]), "from": fmt(clock[0]), "to": fmt(clock[-1] + day),
            "blocking_gaps": len(gaps), "tk": entry, "ref_bars": len(log.bars), "ref_events": len(log.events)}
    (work / f"{name}.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"{name}: ticks {len(utc):,}, test month {n_test:,}, bars {len(log.bars)}, events {len(log.events)}, blocking gaps {len(gaps)}")


def nautilus(work: Path, name: str) -> None:
    from vektorix.backtest import turtle_nautilus as tn

    meta, clock, utc, bid, ask = arrays(work, name)
    cat = json.loads(Path(meta["catalog"]).read_text(encoding="utf-8")) if "catalog" in meta else None
    gap = GapIndex.from_catalog(cat, meta["symbol"]).in_gap if cat else None
    log = tn.run(clock, utc, bid, ask, meta["frame_sec"] * 1000, tr.Spec(digits=meta["digits"], contract_size=meta["contract"]),
                 trade_from=meta["ticks"] - meta["test_month_ticks"], in_gap=gap)
    write_log(work, name, "nt", log, clock)
    print(f"{name}: nautilus bars {len(log.bars)}, events {len(log.events)}")


def read_csv(path: Path) -> list[list[str]] | None:
    if not path.is_file():
        return None
    raw = path.read_bytes()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("ascii", "replace")
    return [line.split(",") for line in text.replace("\r", "").strip().split("\n")[1:] if line]


def diff_rows(a: list[list[str]], b: list[list[str]], atr_col: int | None) -> tuple[int, int, list[Any]]:
    """Rows equal / rows different, and the first difference. ATR is compared as a number (tolerance 1e-6)."""
    same = bad = 0
    first: list[Any] = []
    for k in range(max(len(a), len(b))):
        x, y = (a[k] if k < len(a) else None), (b[k] if k < len(b) else None)
        ok = x is not None and y is not None and len(x) == len(y)
        if ok:
            assert x is not None and y is not None
            for c, (u, v) in enumerate(zip(x, y, strict=True)):
                if c == atr_col:
                    nan_u, nan_v = u == "nan", v == "nan"
                    ok = ok and (nan_u == nan_v) and (nan_u or abs(float(u) - float(v)) <= 1e-6)
                else:
                    ok = ok and u == v
        same, bad = same + ok, bad + (not ok)
        if not ok and not first:
            first = [k, x, y]
    return same, bad, first


def compare(work: Path, name: str, mt5_out: Path) -> None:
    ref_b, ref_e = read_csv(work / f"{name}.ref.bars.csv"), read_csv(work / f"{name}.ref.events.csv")
    assert ref_b is not None and ref_e is not None
    out: dict[str, Any] = {"name": name, "reference": {"bars": len(ref_b), "events": len(ref_e)}, "checks": []}
    for engine, bars, events in (("nautilus", read_csv(work / f"{name}.nt.bars.csv"), read_csv(work / f"{name}.nt.events.csv")),
                                 ("mt5", read_csv(mt5_out / f"{name}.bars.csv"), read_csv(mt5_out / f"{name}.events.csv"))):
        for what, ref, got, atr_col in (("bars", ref_b, bars, 9), ("events", ref_e, events, None)):
            if got is None:
                out["checks"].append({"engine": engine, "what": what, "verdict": "BLOCKED", "note": "log file missing"})
                continue
            if any(r[1] == "ERROR" for r in got) if what == "events" else False:
                out["checks"].append({"engine": engine, "what": what, "verdict": "UNEXPLAINED", "note": "engine wrote an ERROR event",
                                      "first": next(r for r in got if r[1] == "ERROR")})
                continue
            same, bad, first = diff_rows(ref, got, atr_col)
            out["checks"].append({"engine": engine, "what": what, "rows_reference": len(ref), "rows_engine": len(got), "rows_equal": same,
                                  "rows_different": bad, "verdict": "PASS" if bad == 0 else "UNEXPLAINED", "first_difference": first})
    (work / f"{name}.result.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for c in out["checks"]:
        print(f"{name} {c['engine']:8} {c['what']:6} {c['verdict']:11} equal {c.get('rows_equal', '-')} / {c.get('rows_reference', '-')}"
              + (f"  first diff: {c['first_difference']}" if c.get("first_difference") else "") + (f"  {c['note']}" if c.get("note") else ""))


def main() -> None:
    cmd = sys.argv[1]
    if cmd == "prepare":
        root, catalog, symbol, month, tf, work = sys.argv[2:8]
        prepare(Path(root), Path(catalog), symbol, month, tf, Path(work))
        meta_path = Path(work) / f"TP_{symbol}_{month}_{tf}.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["catalog"] = str(Path(catalog).resolve())
        meta_path.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    elif cmd == "nautilus":
        nautilus(Path(sys.argv[2]), sys.argv[3])
    elif cmd == "compare":
        compare(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
