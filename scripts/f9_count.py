"""F9 signal census: how many entries the rules give per instrument, 2016-10 .. 2026-10. NO P/L.

Only quotes from T0 - 10 min to T0 + 6 min are ever loaded into the tables; the longest entry delay is 5 min, so nothing after
the entry minute can be seen. View (b) is counted with the fixed starting equity ($50 / $100): the stop loss of the minimum lot
must stay within 3 % of it, and the margin of that lot must still be covered at the stop.
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest import f9_events as f9
from vektorix.backtest.f2_reference import S_MED_FROZEN
from vektorix.backtest.f6_data import FIRST_MONTH, LAST_MONTH, digits_of, load_ticks
from vektorix.backtest.f6_sizing import SINGLE_TRADE_LOSS_MAX, SymbolSpec
from vektorix.backtest.f9_runner import CENT_LOT, CENT_SPREAD, scenario
from vektorix.backtest.trials import month_range

SPECS = {
    "EURUSD": SymbolSpec(5, 100_000),
    "GBPUSD": SymbolSpec(5, 100_000),
    "XAUUSD": SymbolSpec(3, 100),
}
EQUITIES = (
    50,
    80,
    90,
    100,
    110,
)  # 50 and 100 are the deposits; the others show how the count moves with the balance
BEFORE_MS, AFTER_MS = 10 * f9.MIN, 6 * f9.MIN


def month_windows(job: tuple[str, str, str, list[int]]) -> dict[int, f9.Ticks]:
    root, symbol, month, t0s = job
    if digits_of(Path(root), symbol, month) != SPECS[symbol].digits:
        raise ValueError(f"{symbol} {month}: unexpected price decimals")
    ts, bid, ask, _ = load_ticks(Path(root), symbol, month, month)
    out = {}
    for t0 in t0s:
        a, b = np.searchsorted(ts, [t0 - BEFORE_MS, t0 + AFTER_MS])
        out[t0] = (ts[a:b].copy(), bid[a:b].copy(), ask[a:b].copy())
    return out


def month_of(ms: int) -> str:
    return str(np.datetime64(ms, "ms").astype("datetime64[M]"))


def year_of(ms: int) -> str:
    return month_of(ms)[:4]


def fits(sig: f9.Signal, equity: float, spec: SymbolSpec) -> bool:
    """View (b) at a fixed equity: 3 % cap on the minimum lot, and its margin covered at the stop."""
    loss = sig.stop_points * spec.usd_per_point_lot * spec.lot_min
    margin = spec.lot_min * spec.contract_size * sig.entry * 10.0**-spec.digits / spec.leverage
    return loss <= SINGLE_TRADE_LOSS_MAX * equity + 1e-9 and margin < equity - loss


def cost_r(sig: f9.Signal, ticks: f9.Ticks, symbol: str, stress: bool) -> float:
    """Round-trip cost as a share of the stop distance at the spread of the entry tick: the Cent spread alone, or with
    ``stress`` the acceptance view of ``f9_runner.scenario`` (wider spread and slippage at entry and exit)."""
    ts, bid, ask = ticks
    i = int(np.searchsorted(ts, sig.entry_ms))
    raw = float(ask[i] - bid[i])
    if not stress:
        return CENT_SPREAD * raw / sig.stop_points
    s = scenario(symbol)
    spread = s.spread_mult * raw
    return (spread + 2 * (s.slip_points + s.slip_spread_mult * spread)) / sig.stop_points


def census(
    plans: list[f9.Plan],
    ticks: dict[int, f9.Ticks],
    symbol: str,
    t_min: int,
    k: float,
    cent: bool = False,
) -> dict[str, Any]:
    spec = SPECS[symbol]
    if cent:
        spec = replace(spec, contract_size=spec.contract_size * CENT_LOT)
    mult = CENT_SPREAD if cent else 1.0
    sig = f9.signals(plans, ticks, symbol, t_min, k, S_MED_FROZEN[symbol], mult)
    entries = [s for s in sig if s.status == "ENTRY"]
    d = [s.stop_points for s in entries]
    out: dict[str, Any] = {
        "events": len(plans),
        "status": dict(Counter(s.status for s in sig)),
        "entries": len(entries),
        "entries_by_class": dict(Counter(s.plan.name for s in entries)),
        "entries_by_year": dict(sorted(Counter(year_of(s.entry_ms) for s in entries).items())),
        "truncated_hold": sum(s.plan.truncated for s in entries),
        "contaminated": sum(s.plan.contaminated for s in entries),
        "stop_points_p10_p50_p90": [int(x) for x in np.percentile(d, [10, 50, 90])] if d else [],
    }
    for eq in EQUITIES:
        ok = [s for s in entries if fits(s, eq, spec)]
        out[f"view_b_{eq}"] = len(ok)
        if eq in (50, 100):
            years = Counter(year_of(s.entry_ms) for s in ok)
            out[f"view_b_{eq}_by_year"] = dict(sorted(years.items()))
            out[f"view_b_{eq}_by_class"] = dict(Counter(s.plan.name for s in ok))
    if cent and entries:
        for name, stress in (("cost_share_spread", False), ("cost_share_s2", True)):
            c = [cost_r(s, ticks[s.plan.t0], symbol, stress) for s in entries]
            out[f"{name}_p50_p90"] = [round(float(x), 3) for x in np.percentile(c, [50, 90])]
        lev = [0.01 * s.entry / s.stop_points for s in entries]  # notional / equity at 1 % risk
        out["leverage_at_1pct_p50_max"] = [round(float(x), 1) for x in (np.median(lev), max(lev))]
        out["leverage_over_10"] = sum(x > 10 for x in lev)
    return out


def alignment(events: list[f9.Event], ticks: dict[int, f9.Ticks], symbol: str) -> dict[str, Any]:
    """Do ticks speed up at the release time? Quote counts only: proves the calendar time, not a price effect."""
    res: dict[str, list[tuple[int, int]]] = {}
    for e in events:
        if e.t0 in ticks and e.scheduled and e.name in f9.UNIVERSE[symbol]:
            ts = ticks[e.t0][0] - e.t0
            era = "2017-04..2021-12" if "2017-04" <= month_of(e.t0) <= "2021-12" else "new"
            pair = (
                int(((ts >= -60_000) & (ts < -10_000)).sum()),
                int(((ts >= -10_000) & (ts < 40_000)).sum()),
            )
            res.setdefault(f"{e.name} {era}", []).append(pair)
    return {
        k: {
            "n": len(v),
            "median_ticks_50s_before_after": [float(np.median([x[i] for x in v])) for i in (0, 1)],
            "share_faster_after": round(float(np.mean([b > a for a, b in v])), 2),
        }
        for k, v in sorted(res.items())
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True, help="data/curated/exness")
    ap.add_argument("--events", type=Path, default=Path("docs/research/f9/events_2016_2026.csv"))
    ap.add_argument("--out", type=Path, default=Path("docs/research/f9/signal_census.json"))
    ap.add_argument("--cent", action="store_true", help="Standard Cent model")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    events = f9.load_events(a.events)
    months = set(month_range(FIRST_MONTH, LAST_MONTH))
    jobs = []
    for symbol in SPECS:
        by_month: dict[str, set[int]] = {}
        for e in events:
            if e.name in f9.UNIVERSE[symbol] and month_of(e.t0) in months:
                by_month.setdefault(month_of(e.t0), set()).add(e.t0)
        jobs += [(str(a.root), symbol, m, sorted(t)) for m, t in sorted(by_month.items())]
    ticks: dict[str, dict[int, f9.Ticks]] = {s: {} for s in SPECS}
    start = time.monotonic()
    with ProcessPoolExecutor(a.workers) as pool:
        for i, (job, part) in enumerate(zip(jobs, pool.map(month_windows, jobs), strict=True), 1):
            ticks[job[1]].update(part)
            if i % 25 == 0 or i == len(jobs):
                el = time.monotonic() - start
                print(
                    f"Progress: {i}/{len(jobs)} ({100 * i / len(jobs):.1f}%) elapsed {el:.0f}s ETA {el / i * (len(jobs) - i):.0f}s {job[1]} {job[2]}",
                    flush=True,
                )
    report: dict[str, Any] = {"window": [FIRST_MONTH, LAST_MONTH], "census": {}, "alignment": {}}
    for symbol in SPECS:
        report["alignment"][symbol] = alignment(events, ticks[symbol], symbol)
        for tiers in ((1,), (1, 2)):
            todo = f9.plans(events, symbol, tiers)
            for t_min in (1, 5):
                for k in (1.0, 1.5):
                    key = f"{symbol} tier{'+'.join(map(str, tiers))} T{t_min} k{k}"
                    r = report["census"][key] = census(
                        todo, ticks[symbol], symbol, t_min, k, a.cent
                    )
                    print(
                        f"{key:28s} events {r['events']:4d}  entries (a) {r['entries']:4d}  (b) $50 {r['view_b_50']:4d}  $100 {r['view_b_100']:4d}  stop p10/50/90 {r['stop_points_p10_p50_p90']}"
                    )
    a.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
