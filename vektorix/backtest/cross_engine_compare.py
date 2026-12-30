"""Three-way comparison for Gate 2: hand-derived expectation vs Nautilus vs MT5, per fixture.

Verdicts (``CROSS_ENGINE_TEST_PLAN.md`` section 5):

``MATCH``        the engines agree with each other and with the fixture.
``CONVENTION``   the engines differ, but each value is one of the conventions the fixture lists as legitimate.
``DATA``         MT5 did not store or did not deliver the tick sequence it was given.
``UNEXPLAINED``  any other difference. A human may later reclassify it as ``BUG`` after finding the cause.
``MISSING``      the MT5 output for that check is absent (not run yet) - never counted as a pass.

MT5 output files, all under one directory (written by ``mql5/Gate2_ImportTicks.mq5`` and
``mql5/Gate2_ScriptedOrders.mq5``):

``<id>.readback.csv``  ``time_msc,bid,ask``  ticks read back from the custom symbol (CopyTicksRange)
``<id>.ticks.csv``     ``time_msc,bid,ask``  ticks the tester delivered to OnTick
``<id>.fills.csv``     ``tick_index,time_msc,entry,reason,price,volume,commission,profit``
``<id>.bars.csv``      ``time_s,open,high,low,close,tick_volume``  M1 bars as MT5 holds them (GT-11)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vektorix.backtest import cross_engine_fixtures as cx
from vektorix.backtest.mt5_ticks import read_tick_csv

VERDICTS = ("MATCH", "CONVENTION", "DATA", "UNEXPLAINED", "MISSING")


@dataclass(frozen=True)
class Check:
    fixture: str
    name: str
    expected: Any
    nautilus: Any
    mt5: Any
    verdict: str
    note: str = ""


def expected_fills(fx: cx.Fixture) -> list[dict[str, Any]]:
    """Fills the fixture's hand-derived ``expected`` block implies; ``None`` means "not pinned by the fixture"."""
    if not fx.orders:
        return []
    e, order = fx.expected, fx.orders[0]
    out: list[dict[str, Any]] = [{"role": "ENTRY", "ts_ms": fx.ticks[order.at].ts_ms, "prices": [e["entry_price"]], "lots": order.lots}]
    if "exit_price" in e or "exit_price_candidates" in e:
        ts = e.get("exit_ts_ms", fx.ticks[e["exit_index"]].ts_ms if "exit_index" in e else None)
        prices = sorted(e["exit_price_candidates"].values()) if "exit_price_candidates" in e else [e["exit_price"]]
        out.append({"role": e.get("exit_reason"), "ts_ms": ts, "prices": prices, "lots": order.lots})
    return out


def load_mt5(out_dir: Path, fx: cx.Fixture) -> dict[str, Any]:
    """Read whatever MT5 produced for one fixture; a missing file gives ``None`` for that part."""
    def rows(suffix: str) -> list[tuple[int, int, int]] | None:
        path = out_dir / f"{fx.id}.{suffix}.csv"
        return read_tick_csv(path, fx.digits) if path.exists() else None

    scale = 10**fx.digits
    fills: list[dict[str, Any]] | None = None
    path = out_dir / f"{fx.id}.fills.csv"
    if path.exists():
        fills = []
        for line in path.read_text(encoding="ascii").splitlines():
            if not line.strip():
                continue
            _index, ts, entry, reason, price, volume = line.split(",")[:6]
            role = "ENTRY" if entry == "IN" else (reason if reason in ("SL", "TP") else "EXIT")
            fills.append({"role": role, "ts_ms": int(ts), "price": round(float(price) * scale), "lots": round(float(volume), 2)})
    def bars(suffix: str) -> list[list[int]] | None:
        path = out_dir / f"{fx.id}.{suffix}.csv"
        if not path.exists():
            return None
        out: list[list[int]] = []
        for line in path.read_text(encoding="ascii").splitlines():
            if line.strip():
                t, o, h, lo, c, n = line.split(",")[:6]
                out.append([int(t) * 1000, *(round(float(v) * scale) for v in (o, h, lo, c)), int(n)])
        # warm-up history written before the first tick's day is not part of the fixture
        return [bar for bar in out if bar[0] >= fx.ticks[0].ts_ms // 86_400_000 * 86_400_000]

    return {"readback": rows("readback"), "ticks": rows("ticks"), "fills": fills, "bars": bars("bars"),
            "bars_H4": bars("bars_H4"), "bars_D1": bars("bars_D1")}


def _digest_check(fx: cx.Fixture, name: str, nautilus: Any, rows: list[tuple[int, int, int]] | None, in_range_only: bool = False) -> Check:
    end_ms = fx.expected.get("end_ms") if in_range_only else None
    source = [(t.ts_ms, t.bid, t.ask) for t in fx.ticks if end_ms is None or t.ts_ms <= end_ms]
    want = cx.sequence_digest(source)
    if rows is None:
        return Check(fx.id, name, want[:12], nautilus, None, "MISSING")
    got = cx.sequence_digest(rows)
    if got == want:
        return Check(fx.id, name, want[:12], nautilus, got[:12], "MATCH")
    it = iter(source)
    subsequence = all(row in it for row in rows)
    note = f"{len(rows)} rows instead of {len(source)}"
    note += "; a subsequence of the source (rows dropped or merged)" if subsequence else "; contains rows that are not in the source or are reordered"
    return Check(fx.id, name, want[:12], nautilus, got[:12], "DATA", note)


def compare_fixture(fx: cx.Fixture, nautilus: dict[str, Any], mt5: dict[str, Any]) -> list[Check]:
    nt_digest = nautilus["tick_digest"][:12]
    checks = [_digest_check(fx, "ticks stored (read-back)", nt_digest, mt5["readback"]),
              _digest_check(fx, "ticks delivered to the EA", nt_digest, mt5["ticks"], in_range_only=True)]
    want = expected_fills(fx)
    if want:
        nt_fills, mt_fills = nautilus["fills"], mt5["fills"]
        if mt_fills is None:
            checks.append(Check(fx.id, "fills", len(want), len(nt_fills), None, "MISSING"))
        else:
            # Observed (MT5 build 6320): the tester closes a position that is still open when the test ends, at the
            # last tick (bid for a long, ask for a short). Nautilus leaves it open. Exactly that deal is a convention.
            last = [t for t in fx.ticks if t.ts_ms <= fx.expected.get("end_ms", t.ts_ms)][-1]
            close_px = last.bid if fx.orders[0].side == "BUY" else last.ask
            if (len(mt_fills) == len(want) + 1 == len(nt_fills) + 1 and len(want) == 1 and mt_fills[-1]["role"] == "EXIT"
                    and (mt_fills[-1]["ts_ms"], mt_fills[-1]["price"]) == (last.ts_ms, close_px)):
                checks.append(Check(fx.id, "open position at end of test", "left open", "left open",
                                    f"closed at {close_px} on the last tick", "CONVENTION", "MT5 tester force-closes at the end of the test"))
                mt_fills = mt_fills[:-1]
            ok = len(mt_fills) == len(want) == len(nt_fills)
            checks.append(Check(fx.id, "fill count", len(want), len(nt_fills), len(mt_fills), "MATCH" if ok else "UNEXPLAINED"))
            for i, exp in enumerate(want):
                nt = nt_fills[i] if i < len(nt_fills) else None
                mt = mt_fills[i] if i < len(mt_fills) else None
                if nt is None or mt is None:
                    continue
                label = f"fill {i} ({exp['role'] or 'exit'})"
                if exp["role"] is not None:
                    same = nt["role"] == mt["role"] == exp["role"]
                    checks.append(Check(fx.id, f"{label} reason", exp["role"], nt["role"], mt["role"], "MATCH" if same else "UNEXPLAINED"))
                same = nt["ts_ms"] == mt["ts_ms"] and exp["ts_ms"] in (None, mt["ts_ms"])
                checks.append(Check(fx.id, f"{label} time", exp["ts_ms"], nt["ts_ms"], mt["ts_ms"], "MATCH" if same else "UNEXPLAINED"))
                allowed = exp["prices"]
                if nt["price"] in allowed and mt["price"] in allowed:
                    verdict = "MATCH" if nt["price"] == mt["price"] else "CONVENTION"
                else:
                    verdict = "UNEXPLAINED"
                checks.append(Check(fx.id, f"{label} price", allowed if len(allowed) > 1 else allowed[0], nt["price"], mt["price"], verdict))
                same = nt["lots"] == mt["lots"] == exp["lots"]
                checks.append(Check(fx.id, f"{label} lots", exp["lots"], nt["lots"], mt["lots"], "MATCH" if same else "UNEXPLAINED"))
    for key, label, source in (("m1_bid_bars", "M1 bid bars", "bars"), ("h4_bid_bars", "H4 bid bars", "bars_H4"), ("d1_bid_bars", "D1 bid bars", "bars_D1")):
        if key not in fx.expected or fx.id == "GT-12":
            continue  # GT-12 is on the UTC clock; its H4/D1 expectation is checked on GT-12-server
        ref = fx.expected[key]
        got = mt5.get(source)
        if got is None:
            checks.append(Check(fx.id, label, len(ref), "own builder", None, "MISSING"))
        else:
            first = next((i for i, (x, y) in enumerate(zip(got, ref, strict=False)) if x != y), min(len(got), len(ref)))
            checks.append(Check(fx.id, label, len(ref), "own builder", len(got), "MATCH" if got == ref else "UNEXPLAINED",
                                "" if got == ref else f"first difference at bar {first}"))
    return checks


def summarise(checks: list[Check]) -> dict[str, Any]:
    counts = {v: sum(1 for c in checks if c.verdict == v) for v in VERDICTS}
    passed = counts["DATA"] == 0 and counts["UNEXPLAINED"] == 0 and counts["MISSING"] == 0 and len(checks) > 0
    return {"counts": counts, "checks": len(checks), "gate": "PASS" if passed else ("BLOCKED" if counts["MISSING"] == len(checks) else "FAIL")}


def to_markdown(checks: list[Check], summary: dict[str, Any]) -> str:
    lines = ["# Gate 2 — Nautilus va MT5 solishtiruvi", "",
             f"**Natija: {summary['gate']}** · tekshiruvlar: {summary['checks']} · "
             + " · ".join(f"{k}: {v}" for k, v in summary["counts"].items()), "",
             "| Fixture | Tekshiruv | Kutilgan | Nautilus | MT5 | Hukm | Izoh |", "|---|---|---|---|---|---|---|"]
    for c in checks:
        mt5 = "—" if c.mt5 is None else c.mt5
        lines.append(f"| {c.fixture} | {c.name} | {c.expected} | {c.nautilus} | {mt5} | {c.verdict} | {c.note} |")
    return "\n".join(lines) + "\n"
