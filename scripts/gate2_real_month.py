"""Gate 2 on one real instrument-month: prepare the MT5 hand-over, then compare MT5 with the source and Nautilus.

  prepare CURATED_ROOT SYMBOL YYYY-MM WORK_DIR [ny]
      with `ny` the ticks are moved to the NY-close server clock first (name gets the suffix _NY)
      writes WORK_DIR/<name>.tk and <name>.json (tick digest, dates, deterministic scripted orders + reference fills)
  compare WORK_DIR NAME MT5_OUT_DIR
      reads <name>.readback.csv / .ticks.csv / .bars.csv / .fills.csv written by MT5 and writes WORK_DIR/<name>.result.json

Scripted orders are NOT a strategy: five market orders at fixed fractions of the month, alternating side, with a
symmetric SL/TP, used only to see whether both engines fill the same ticks at the same prices. The reference fills
are computed here by a third, independent rule (entry at the order tick's ask/bid; long exits on bid, short on ask;
SL at the triggering tick's price, TP at its level). No PnL or margin is compared: the custom symbol's contract and
currency settings are test settings, not a broker specification.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from vektorix.backtest import cross_engine_fixtures as cx
from vektorix.backtest import mt5_ticks as mt

FRACTIONS = (0.1, 0.3, 0.5, 0.7, 0.9)
MIN_DISTANCE_POINTS = 30
SPREAD_MULTIPLE = 3  # SL/TP at least this many spreads away: MT5 rejects stops inside the spread ("Invalid stops")


def reference_fill(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, at: int, side: str, sl: int, tp: int) -> list[dict[str, Any]]:
    entry = int(ask[at] if side == "BUY" else bid[at])
    fills = [{"role": "ENTRY", "index": at, "ts_ms": int(ts[at]), "price": entry}]
    px = bid[at + 1:] if side == "BUY" else ask[at + 1:]
    hit_sl = np.flatnonzero(px <= sl if side == "BUY" else px >= sl)
    hit_tp = np.flatnonzero(px >= tp if side == "BUY" else px <= tp)
    never = len(px)
    first_sl = int(hit_sl[0]) if len(hit_sl) else never
    first_tp = int(hit_tp[0]) if len(hit_tp) else never
    if first_sl == never and first_tp == never:
        return fills
    if first_sl < first_tp:
        j = at + 1 + first_sl
        fills.append({"role": "SL", "index": j, "ts_ms": int(ts[j]), "price": int(px[first_sl])})
    else:
        j = at + 1 + first_tp
        fills.append({"role": "TP", "index": j, "ts_ms": int(ts[j]), "price": tp, "price_on_touch": int(px[first_tp])})
    return fills


def prepare(root: Path, symbol: str, month: str, work: Path, ny_clock: bool = False) -> None:
    name = f"EX_{symbol}_{month}"
    entry = mt.parquet_to_tk(root / symbol / f"{month}.parquet", work, name)
    ts, bid, ask = mt.read_tk(work / f"{name}.tk", entry["digits"])
    if ny_clock:  # same ticks on the NY-close server clock; write_tk refuses the file if time ever goes backwards
        extra = {k: entry[k] for k in ("source", "ts_precision", "pipeline_version")}
        name += "_NY"
        ts = mt.ny_close_server_ms_np(ts)
        entry = {**mt.write_tk(work / f"{name}.tk", ts, bid, ask, entry["digits"]), **extra, "clock": "NY-close server time"}
    orders, expected, last_exit = [], [], -1
    for k, frac in enumerate(FRACTIONS):
        at = max(int(len(ts) * frac), last_exit + 1)
        side = "BUY" if k % 2 == 0 else "SELL"
        price = int(ask[at] if side == "BUY" else bid[at])
        sign = 1 if side == "BUY" else -1
        distance = max(MIN_DISTANCE_POINTS, SPREAD_MULTIPLE * int(ask[at] - bid[at]))
        sl, tp = price - sign * distance, price + sign * distance
        if not (sl < bid[at] < tp if side == "BUY" else tp < ask[at] < sl):
            raise SystemExit(f"order {k}: stops are not on the right side of the market")
        fills = reference_fill(ts, bid, ask, at, side, sl, tp)
        if len(fills) != 2:
            raise SystemExit(f"order {k} at tick {at} never exits inside the month; choose other fractions")
        last_exit = fills[1]["index"]
        orders.append(cx.Order(at=at, side=side, lots=0.10, sl=sl, tp=tp))
        expected += fills
    first, last = pd.Timestamp(int(ts[0]), unit="ms"), pd.Timestamp(int(ts[-1]), unit="ms")
    meta = {"name": name, "symbol": symbol, "month": month, "clock": "UTC", **entry,
            "from": first.strftime("%Y.%m.%d"), # observed (build 6320): ticks stamped 23:59:59 on the day before ToDate are not delivered, so the range ends a day later
            "to": (last.normalize() + pd.Timedelta(days=2)).strftime("%Y.%m.%d"),
            "orders": [o.__dict__ for o in orders], "orders_spec": ";".join(f"{o.at}:{o.side}:{o.lots:.2f}:{o.sl}:{o.tp}" for o in orders),
            "reference_fills": expected}
    (work / f"{name}.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"{name}: {entry['ticks']} ticks, {entry['bytes'] / 1e6:.1f} MB, from {meta['from']} to {meta['to']}")
    print("orders_spec:", meta["orders_spec"])


def _csv_arrays(path: Path, digits: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    frame = pd.read_csv(path, header=None, names=["t", "b", "a"], dtype={"t": np.int64, "b": float, "a": float})
    scale = 10**digits
    return frame["t"].to_numpy(), np.rint(frame["b"].to_numpy() * scale).astype(np.int64), np.rint(frame["a"].to_numpy() * scale).astype(np.int64)


def _first_difference(a: tuple[np.ndarray, ...], b: tuple[np.ndarray, ...]) -> str:
    n = min(len(a[0]), len(b[0]))
    for col, label in enumerate(("time", "bid", "ask")):
        bad = np.flatnonzero(a[col][:n] != b[col][:n])
        if len(bad):
            i = int(bad[0])
            return f"first {label} difference at row {i}: source {int(a[col][i])}, MT5 {int(b[col][i])}; {len(bad)} rows differ in {label}"
    return f"lengths differ: source {len(a[0])}, MT5 {len(b[0])}"


def compare(work: Path, name: str, out: Path) -> int:
    meta = json.loads((work / f"{name}.json").read_text(encoding="utf-8"))
    digits = meta["digits"]
    src = mt.read_tk(work / f"{name}.tk", digits)
    checks: list[dict[str, Any]] = []

    def add(check: str, expected: Any, mt5: Any, verdict: str, note: str = "") -> None:
        checks.append({"check": check, "expected": expected, "mt5": mt5, "verdict": verdict, "note": note})

    for label, suffix in (("ticks stored (read-back)", "readback"), ("ticks delivered to the EA", "ticks")):
        path = out / f"{name}.{suffix}.csv"
        if not path.exists():
            add(label, meta["tick_digest"][:12], None, "MISSING")
            continue
        got = _csv_arrays(path, digits)
        digest = mt.digest_arrays(*got)
        same = digest == meta["tick_digest"]
        add(label, f"{meta['ticks']} ticks, {meta['tick_digest'][:12]}", f"{len(got[0])} ticks, {digest[:12]}",
            "MATCH" if same else "DATA", "" if same else _first_difference(src, got))

    def bar_hash(bars: Sequence[tuple[int, ...]]) -> str:
        return hashlib.sha256("\n".join(",".join(str(v) for v in b) for b in bars).encode("ascii")).hexdigest()[:12]

    grid = "NY 17:00 grid" if meta["clock"] != "UTC" else "UTC grid"
    for label, suffix, frame_ms in (("M1", "bars", 60_000), ("H4", "bars_H4", 14_400_000), ("D1", "bars_D1", 86_400_000)):
        path = out / f"{name}.{suffix}.csv"
        if not path.exists():
            add(f"{label} bid bars", None, None, "MISSING")
            continue
        ref_bars = [(b.open_ms // 1000, b.open, b.high, b.low, b.close, b.ticks) for b in mt.bars_np(*src, frame_ms=frame_ms)]
        frame = pd.read_csv(path, header=None, names=["t", "o", "h", "l", "c", "n"])
        scale = 10**digits
        got_bars = [(int(t), *(round(float(v) * scale) for v in (o, h, lo, c)), int(n)) for t, o, h, lo, c, n in frame.itertuples(index=False, name=None)
               if int(t) * 1000 >= meta["first_ms"] // frame_ms * frame_ms]
        differing = len(set(ref_bars) ^ set(got_bars))
        add(f"{label} bid bars, {grid} (open time, OHLC, tick count)", f"{len(ref_bars)} bars, {bar_hash(ref_bars)}", f"{len(got_bars)} bars, {bar_hash(got_bars)}",
            "MATCH" if got_bars == ref_bars else "UNEXPLAINED", "" if got_bars == ref_bars else f"{differing} bars differ")
        checks[-1].update({"timeframe": label, "grid": grid, "ref_bars": len(ref_bars), "mt5_bars": len(got_bars), "ref_hash": bar_hash(ref_bars),
                           "mt5_hash": bar_hash(got_bars), "bars_differing": differing})

    path = out / f"{name}.fills.csv"
    ref_fills = meta["reference_fills"]
    if not path.exists():
        add("fills", len(ref_fills), None, "MISSING")
    else:
        scale = 10**digits
        mt_fills = []
        for line in path.read_text(encoding="ascii").splitlines():
            if line.strip():
                _i, ts, entry, reason, price = line.split(",")[:5]
                role = "ENTRY" if entry == "IN" else (reason if reason in ("SL", "TP") else "EXIT")
                mt_fills.append({"role": role, "ts_ms": int(ts), "price": round(float(price) * scale)})
        started = time.time()
        ticks = tuple(cx.Tick(int(t), int(b), int(a)) for t, b, a in zip(*src, strict=True))
        orders = tuple(cx.Order(**o) for o in meta["orders"])
        from vektorix.backtest import (
            cross_engine_nautilus as nt,  # imported late: needs the nautilus extra
        )

        strategy = nt.run(cx.Fixture(name, "real month", digits, ticks, orders))
        nt_fills = [{"role": f["role"], "ts_ms": f["ts_ms"], "price": f["price"]} for f in strategy.fills]
        nautilus_seconds = round(time.time() - started, 1)
        nt_digest = cx.sequence_digest(strategy.seen)
        add("ticks delivered to the Nautilus strategy", meta["tick_digest"][:12], nt_digest[:12], "MATCH" if nt_digest == meta["tick_digest"] else "DATA")
        strip = [{k: f[k] for k in ("role", "ts_ms", "price")} for f in ref_fills]
        add("fill count (reference / Nautilus / MT5)", len(strip), f"{len(nt_fills)} / {len(mt_fills)}",
            "MATCH" if len(strip) == len(nt_fills) == len(mt_fills) else "UNEXPLAINED")
        for i, exp in enumerate(strip):
            nt_f = nt_fills[i] if i < len(nt_fills) else None
            mt_f = mt_fills[i] if i < len(mt_fills) else None
            allowed = {exp["price"], ref_fills[i].get("price_on_touch", exp["price"])}  # TP jumped over: limit price or tick price
            verdict, note = "UNEXPLAINED", ""
            if exp == nt_f == mt_f:
                verdict = "MATCH"
            elif nt_f and mt_f and all((f["role"], f["ts_ms"]) == (exp["role"], exp["ts_ms"]) and f["price"] in allowed for f in (nt_f, mt_f)):
                verdict, note = "CONVENTION", "take-profit jumped over: Nautilus fills at the limit price, MT5 at the better tick price"
            add(f"fill {i} ({exp['role']}): time and price", exp, {"nautilus": nt_f, "mt5": mt_f}, verdict, note)
        meta["nautilus_seconds"] = nautilus_seconds

    counts = {v: sum(1 for c in checks if c["verdict"] == v) for v in ("MATCH", "CONVENTION", "DATA", "UNEXPLAINED", "MISSING")}
    gate = "PASS" if counts["DATA"] == counts["UNEXPLAINED"] == counts["MISSING"] == 0 else "FAIL"
    result = {"name": name, "clock": meta["clock"], "first_ms": meta["first_ms"], "last_ms": meta["last_ms"], "ticks": meta["ticks"], "max_ticks_per_timestamp": meta["max_ticks_per_timestamp"], "ts_precision": meta["ts_precision"],
              "nautilus_seconds": meta.get("nautilus_seconds"), "counts": counts, "gate": gate, "checks": checks}
    (work / f"{name}.result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"{name}: {gate} {counts}")
    for c in checks:
        if c["verdict"] != "MATCH":
            print("  ", c["verdict"], c["check"], "|", c["note"] or c["mt5"])
    return 0 if gate == "PASS" else 1


def main() -> int:
    if sys.argv[1] == "prepare":
        prepare(Path(sys.argv[2]), sys.argv[3], sys.argv[4], Path(sys.argv[5]), ny_clock=len(sys.argv) > 6 and sys.argv[6] == "ny")
        return 0
    if sys.argv[1] == "compare":
        return compare(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main())
