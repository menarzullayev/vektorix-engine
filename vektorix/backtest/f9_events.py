"""F9 post-news momentum: event universe (rules C1-C5) and the entry signal. No exit, no P/L: nothing after the entry tick is read.

Universe: ``F9_tiering_rule.md`` (S2 design) as amended by D-133 (CPI tier 2, GDP advance tier 1).
Signal: at ``T0 + T`` compare the mid move since just before the release with the median absolute move of the previous releases
of the same class; if it is at least ``k`` times that, enter in its direction at the first tick at or after ``T0 + T``.
"""

from __future__ import annotations

import csv
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from vektorix.backtest.costs import stress_ticks

MIN = 60_000
HOLD_MS = 60 * MIN  # H
PRE_MS = 15 * MIN  # C5 window before the release
REF_LAG_MS = (
    10_000  # the reference quote is taken this long before T0: measured clock errors reach 6 s
)
STALE_MS = 5 * MIN  # oldest acceptable reference quote
ENTRY_WAIT_MS = 1 * MIN  # the entry tick must come this soon after the decision
HISTORY, HISTORY_MIN = 12, 6  # previous releases of the class behind the typical move
SPREAD_MAX = {"EURUSD": 15, "GBPUSD": 15, "XAUUSD": 400}  # points, C6

US = ("NFP", "GDP_ADV", "FOMC", "CPI", "PCE", "GDP_REV", "PCE_10")
UNIVERSE = {"EURUSD": (*US, "ECB"), "GBPUSD": (*US, "BOE"), "XAUUSD": US}
TIER = {
    "NFP": 1,
    "FOMC": 1,
    "GDP_ADV": 1,
    "ECB": 1,
    "BOE": 1,
    "CPI": 2,
    "PCE": 2,
    "GDP_REV": 3,
    "PCE_10": 3,
}
RANK = tuple(TIER)  # which class names a merged instant


@dataclass(frozen=True)
class Event:
    name: str
    t0: int  # UTC ms
    next_comm: int | None = (
        None  # next scheduled communication of the same authority (press conference)
    )
    scheduled: bool = True


@dataclass(frozen=True)
class Plan:
    name: str
    tier: int
    t0: int
    exit_by: int  # C4: min(T0 + H, next communication - 1 min)
    contaminated: bool = False

    @property
    def truncated(self) -> bool:
        return self.exit_by < self.t0 + HOLD_MS


@dataclass(frozen=True)
class Signal:
    plan: Plan
    status: str  # ENTRY | WARMUP | NO_MOVE | NO_QUOTE | SKIPPED_SPREAD
    side: int = 0
    move: float = 0.0  # points, mid
    typical: float = 0.0
    entry_ms: int = 0
    entry: int = 0  # integer price
    stop: int = 0

    @property
    def stop_points(self) -> int:
        return abs(self.entry - self.stop)


def _ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


def load_events(path: Path) -> list[Event]:
    with path.open(encoding="utf-8", newline="") as fh:
        return [
            Event(
                r["event"],
                _ms(r["utc"]),
                _ms(r["next_comm_utc"]) if r["next_comm_utc"] else None,
                r["scheduled"] == "1",
            )
            for r in csv.DictReader(fh)
        ]


def plans(events: Iterable[Event], symbol: str, tiers: Sequence[int]) -> list[Plan]:
    """Tradable instants of ``symbol`` for the given tiers, in time order (C1, C2, C4, C5)."""
    pool = sorted(
        (e for e in events if e.scheduled and e.name in UNIVERSE[symbol]),
        key=lambda e: (e.t0, TIER[e.name], RANK.index(e.name)),
    )
    cand = [
        Plan(
            e.name,
            TIER[e.name],
            e.t0,
            min(e.t0 + HOLD_MS, (e.next_comm - MIN) if e.next_comm else e.t0 + HOLD_MS),
        )
        for e in pool
    ]
    first: list[Plan] = []
    for p in (c for c in cand if c.tier == 1):
        if (
            first and p.t0 <= first[-1].exit_by
        ):  # (1) two tier-1 releases: one event at the earlier instant
            first[-1] = replace(first[-1], contaminated=True)
        else:
            first.append(p)
    second: list[Plan] = []
    for p in (c for c in cand if c.tier == 2):
        if any(_collide(p, q) for q in first):  # (2) the tier-1 event is traded
            continue
        if second and _collide(second[-1], p):  # (3) the later one is dropped
            second[-1] = replace(second[-1], contaminated=True)
            continue
        second.append(p)
    out = [p for p in (*first, *second) if p.tier in tiers]
    out = [
        replace(p, contaminated=True)
        if any(c.tier > 1 and c.name != p.name and _collide(p, c) for c in cand)
        else p
        for p in out
    ]
    return sorted(out, key=lambda p: p.t0)


def _collide(a: Plan, b: Plan) -> bool:
    return a.t0 - PRE_MS <= b.t0 <= a.exit_by or b.t0 - PRE_MS <= a.t0 <= b.exit_by


def delay_ms(name: str, symbol: str, t_min: int) -> int:
    """Entry delay T; gold after an FOMC decision waits at least 5 minutes (C6)."""
    return (max(t_min, 5) if name == "FOMC" and symbol == "XAUUSD" else t_min) * MIN


Ticks = tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64]]


def signals(
    todo: Sequence[Plan],
    ticks: Mapping[int, Ticks],
    symbol: str,
    t_min: int,
    k: float,
    buffer: int,
    spread_mult: float = 1.0,
) -> list[Signal]:
    """One ``Signal`` per plan. ``ticks[t0]`` = ``(ts_ms, bid, ask)`` around the release, integer prices.

    ``spread_mult`` widens the quotes about the mid for an account with a larger spread than the tick source. It moves the entry
    and the stop; the move and the spread gate stay on the source quotes, so the set of signals does not depend on it.
    The history of a class holds every earlier release with usable quotes, traded or not, so ``typical`` is known before T0.
    """
    history: dict[str, list[float]] = {}
    out: list[Signal] = []
    for p in todo:
        ts, bid, ask = ticks[p.t0]
        decide = p.t0 + delay_ms(p.name, symbol, t_min)
        ref = int(np.searchsorted(ts, p.t0 - REF_LAG_MS, side="right")) - 1
        end = int(
            np.searchsorted(ts, decide, side="left")
        )  # first tick at or after the decision = the entry tick
        if ref < 0 or ts[ref] < p.t0 - REF_LAG_MS - STALE_MS or end - ref < 2:
            out.append(Signal(p, "NO_QUOTE"))
            continue
        move = float((bid[end - 1] + ask[end - 1]) - (bid[ref] + ask[ref])) / 2
        past = history.setdefault(p.name, [])
        typical = statistics.median(past[-HISTORY:]) if len(past) >= HISTORY_MIN else 0.0
        warm = len(past) >= HISTORY_MIN
        past.append(abs(move))
        if not warm:
            out.append(Signal(p, "WARMUP", move=move))
            continue
        if move == 0 or abs(move) < k * typical:
            out.append(Signal(p, "NO_MOVE", move=move, typical=typical))
            continue
        side = 1 if move > 0 else -1
        if end >= len(ts) or ts[end] > decide + ENTRY_WAIT_MS:
            out.append(Signal(p, "NO_QUOTE", side, move, typical))
            continue
        lo, hi = stress_ticks(bid, ask, spread_mult)
        entry = int(hi[end] if side > 0 else lo[end])
        stop = int(np.min(lo[ref:end])) - buffer if side > 0 else int(np.max(hi[ref:end])) + buffer
        status = "ENTRY" if ask[end] - bid[end] <= SPREAD_MAX[symbol] else "SKIPPED_SPREAD"
        if side * (entry - stop) <= 0:
            status = "SKIPPED_BEYOND_LEVEL"
        out.append(Signal(p, status, side, move, typical, int(ts[end]), entry, stop))
    return out
