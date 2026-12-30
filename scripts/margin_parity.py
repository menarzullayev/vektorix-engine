"""Margin parity M2 / M3: the private ledger's margin rules against the MT5 Strategy Tester (MARGIN_PARITY_TEST_PLAN.md).

  prepare CURATED_ROOT SYMBOL YYYY-MM M2|M3 WORK_DIR
      writes <name>.tk, <name>.json (scripted BUY orders) and <name>.ref.events.csv (what the ledger rules predict)
  compare WORK_DIR NAME MT5_OUT_DIR
      compares the tester's event log with the prediction, writes <name>.result.json

Scripted orders, not a strategy; zero costs. The ledger rules are those of ``multi_replay`` (specification SS-37):
required margin = lots x contract x ask / leverage; an order is refused when it exceeds the free margin
(balance + floating - used margin); at a margin level <= the stop-out level every position is closed at the bid.
The account figures appear only as margin-mechanics evidence of a scripted scenario; nothing here is a result of
a trading rule.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest import mt5_ticks as mt

CONTRACT = {"EURUSD": 100_000.0, "GBPUSD": 100_000.0, "XAUUSD": 100.0}
DEPOSIT, LEVERAGE, STOP_OUT_LEVEL = 10_000.0, 100.0, 0.0
DAY = 86_400_000
COLS = "time_msc,kind,lots,price"


def ledger(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int, contract: float, orders: list[tuple[int, float]],
           stop_out_level: float = STOP_OUT_LEVEL, minute_check: bool = False) -> list[dict[str, Any]]:
    """Events the ledger rules predict. ``orders`` = (time_msc, lots): a BUY on the first tick at or after that time.

    ``minute_check`` models what the MT5 tester was MEASURED to do (convention K3): it evaluates the stop-out only on
    the first tick of each minute, not on every tick. The ledger itself checks every tick.
    """
    minute_open = np.concatenate(([True], np.diff(ts // 60_000) > 0))
    scale = 10**digits
    balance = DEPOSIT
    open_: list[tuple[int, float, float]] = []  # entry price (points), lots, margin
    events: list[dict[str, Any]] = []
    at = [int(np.searchsorted(ts, t, side="left")) for t, _ in orders] + [len(ts)]
    start = 0
    for k, stop in enumerate(at):
        if open_ and stop > start:  # stop-out scan over the ticks before the next order
            value = sum(lots for _, lots, _ in open_) * contract / scale
            cost = sum(px * lots for px, lots, _ in open_) * contract / scale
            used = sum(m for _, _, m in open_)
            equity = balance + value * bid[start:stop] - cost
            hit = np.flatnonzero((100.0 * equity / used <= stop_out_level) & (minute_open[start:stop] if minute_check else True))
            if len(hit):
                j = start + int(hit[0])
                for _px, lots, _ in open_:
                    events.append({"time_msc": int(ts[j]), "kind": "STOP_OUT", "lots": lots, "price": int(bid[j]), "index": j})
                balance = float(equity[int(hit[0])])
                open_ = []
        if k == len(orders):
            break
        j, lots = stop, orders[k][1]
        if j >= len(ts):
            break
        floating = sum((int(bid[j]) - px) * lot for px, lot, _ in open_) * contract / scale
        used = sum(m for _, _, m in open_)
        need = lots * contract * int(ask[j]) / scale / LEVERAGE
        free = balance + floating - used
        ok = need <= free
        events.append({"time_msc": int(ts[j]), "kind": "FILL" if ok else "REFUSED", "lots": lots, "price": int(ask[j]), "index": j,
                       "margin_after": round(used + need if ok else used, 2), "free_before": round(free, 2), "need": round(need, 2)})
        if ok:
            open_.append((int(ask[j]), lots, need))
        start = j + 1
    return events


def prepare(root: Path, symbol: str, month: str, case: str, work: Path) -> None:
    name = f"MP_{symbol}_{month}_{case}"
    work.mkdir(parents=True, exist_ok=True)
    entry = mt.parquet_to_tk(root / symbol / f"{month}.parquet", work, name)
    (work / f"{name}.m1.csv").unlink(missing_ok=True)
    digits = entry["digits"]
    ts, bid, ask = mt.read_tk(work / f"{name}.tk", digits)
    contract = CONTRACT[symbol]
    one_lot = contract * int(ask[0]) / 10**digits / LEVERAGE
    if case == "M2":  # five equal orders an hour apart, each about 30% of the deposit: the fourth or fifth must be refused
        lots = int(DEPOSIT * 0.30 / one_lot * 100) / 100
        t0 = int(ts[0]) + 3_600_000
        orders = [(t0 + k * 3_600_000, lots) for k in range(5)]
        end = int(ts[int(np.searchsorted(ts, t0 + 8 * 3_600_000)) - 1])
    else:  # one order of about 90% of the deposit at the highest bid of the first ten days: the fall afterwards must stop it out
        first = int(np.searchsorted(ts, int(ts[0]) + 10 * DAY))
        j = int(np.argmax(bid[:first]))
        lots = int(DEPOSIT * 0.90 / (contract * int(ask[j]) / 10**digits / LEVERAGE) * 100) / 100
        orders = [(int(ts[j]), lots)]
        end = int(ts[-1])
    cut = int(np.searchsorted(ts, end, side="right"))
    events = ledger(ts[:cut], bid[:cut], ask[:cut], digits, contract, orders)
    k3 = ledger(ts[:cut], bid[:cut], ask[:cut], digits, contract, orders, minute_check=True)
    (work / f"{name}.ref.events.csv").write_text(COLS + "\n" + "".join(f"{e['time_msc']},{e['kind']},{e['lots']:.2f},{e['price']}\n" for e in events),
                                                encoding="ascii", newline="\n")

    def fmt(ms: int) -> str:
        return str(np.datetime64(int(ms) // DAY * DAY, "ms").astype("datetime64[D]")).replace("-", ".")

    meta = {"name": name, "symbol": symbol, "month": month, "case": case, "digits": digits, "contract": contract, "deposit": DEPOSIT, "leverage": LEVERAGE,
            "orders_spec": ";".join(f"{t}:{lot:.2f}" for t, lot in orders), "end_msc": end, "from": fmt(ts[0]), "to": fmt(end + DAY),
            "tk": {k: v for k, v in entry.items() if k != "m1"}, "ref_events": events, "ref_events_minute_check": k3}
    (work / f"{name}.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(f"{name}: orders {len(orders)} x {orders[0][1]:.2f} lot; predicted " + ", ".join(e["kind"] for e in events))


def compare(work: Path, name: str, mt5_out: Path) -> None:
    meta = json.loads((work / f"{name}.json").read_text(encoding="utf-8"))
    scale = 10 ** meta["digits"]
    ref = meta["ref_events"]
    path = mt5_out / f"{name}.events.csv"
    out: dict[str, Any] = {"name": name, "checks": []}
    if not path.is_file():
        out["checks"].append({"what": "events", "verdict": "BLOCKED", "note": "tester log missing"})
    else:
        rows = [r.split(",") for r in path.read_text(encoding="ascii", errors="replace").strip().split("\n")[1:] if r]
        got = [{"time_msc": int(r[0]), "kind": r[1], "lots": float(r[2]), "price": round(float(r[3]) * scale), "retcode": int(r[4]),
                "margin": float(r[5]), "free": float(r[6]), "equity": float(r[7]), "balance": float(r[8])} for r in rows]
        out["mt5_events"] = got
        tail = [e for e in got if e["kind"] == "CLOSED_OTHER"]
        got = [e for e in got if e["kind"] != "CLOSED_OTHER"]
        if tail:  # the tester force-closes what is still open when the test ends (Gate 2 convention K2); the ledger has no such rule
            out["checks"].append({"what": "positions closed by the tester at the end of the test", "mt5": len(tail), "verdict": "CONVENTION",
                                  "note": "Gate 2 K2; deal reason codes " + ",".join(sorted({str(e["retcode"]) for e in tail}))})
        kinds_ref, kinds_got = [e["kind"] for e in ref], [e["kind"] for e in got]
        out["checks"].append({"what": "sequence of outcomes", "reference": kinds_ref, "mt5": kinds_got, "verdict": "PASS" if kinds_ref == kinds_got else "UNEXPLAINED"})
        for k, (a, b) in enumerate(zip(ref, got, strict=False)):
            same = (a["time_msc"], a["kind"], round(a["lots"], 2), a["price"]) == (b["time_msc"], b["kind"], round(b["lots"], 2), b["price"])
            check = {"what": f"event {k + 1} ({a['kind']}): time, lots, price", "reference": [a["time_msc"], a["lots"], a["price"]],
                     "mt5": [b["time_msc"], b["lots"], b["price"]], "verdict": "PASS" if same else "UNEXPLAINED"}
            if not same and a["kind"] == b["kind"] == "STOP_OUT":
                check["ticks_apart_ms"] = b["time_msc"] - a["time_msc"]
                alt = meta.get("ref_events_minute_check", [])
                c = alt[k] if k < len(alt) else None
                if c and (c["time_msc"], c["kind"], round(c["lots"], 2), c["price"]) == (b["time_msc"], b["kind"], round(b["lots"], 2), b["price"]):
                    check["verdict"] = "CONVENTION"
                    check["note"] = "K3: the tester checks the stop-out on the first tick of each minute; the minute-check prediction matches exactly"
                    check["minute_check_prediction"] = [c["time_msc"], c["lots"], c["price"]]
            out["checks"].append(check)
            if a["kind"] == "FILL" and b["kind"] == "FILL":
                d = round(b["margin"] - a["margin_after"], 2)
                out["checks"].append({"what": f"event {k + 1}: used margin after the fill", "reference": a["margin_after"], "mt5": b["margin"], "diff": d,
                                      "verdict": "PASS" if abs(d) <= 0.01 * (k + 1) else "UNEXPLAINED"})
    (work / f"{name}.result.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for c in out["checks"]:
        print(f"{name} {c['verdict']:11} {c['what']}: ref {c.get('reference')} | mt5 {c.get('mt5')}" + (f" | diff {c['diff']}" if "diff" in c else "")
              + (f" | {c['ticks_apart_ms']} ms apart" if "ticks_apart_ms" in c else "") + (f" | {c['note']}" if "note" in c else ""))


def main() -> None:
    if sys.argv[1] == "prepare":
        root, symbol, month, case, work = sys.argv[2:7]
        prepare(Path(root), symbol, month, case, Path(work))
    elif sys.argv[1] == "compare":
        compare(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
