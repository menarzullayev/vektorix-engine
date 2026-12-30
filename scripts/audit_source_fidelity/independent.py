"""Independent re-implementation of six audited trials (source fidelity audit, 2026-12-30).

Written from the original sources and the written specification only. The older engines, their
trade logs and their tests were not opened before this file was committed.

Two readings of every Pine/book strategy:
  spec   - the rule as written in our specification (what the 96 trials claim to test)
  source - the original rule, adding back what the specification changed, one change at a time

This is a check of old results. It selects nothing and registers no trial.
"""

# ruff: noqa: B023 - the closures are called before the loop variable changes

from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

NY, LONDON = ZoneInfo("America/New_York"), ZoneInfo("Europe/London")
BLOCKING = {"SOURCE_GAP", "INSTRUMENT_GAP", "HOLIDAY_CANDIDATE", "SOURCE_TRUNCATION"}
MIN5 = 300_000


@dataclass(frozen=True)
class Inst:
    contract: int
    point: float
    s_med: int  # frozen London spread median, points
    swap_long: float
    swap_short: float

    @property
    def pv(self) -> float:  # USD per point per lot
        return self.contract * self.point


INST = {
    "EURUSD": Inst(100_000, 1e-5, 7, -5.6, 0.0),
    "GBPUSD": Inst(100_000, 1e-5, 9, -1.3, -1.4),
    "XAUUSD": Inst(100, 1e-3, 163, -471.7, 0.0),
}


def rhu(x: float | Fraction) -> int:
    """Round half up to a whole point."""
    return int((Fraction(x) + Fraction(1, 2)) // 1)


def ms(d: datetime) -> int:
    return round(d.timestamp() * 1000)


def local_ms(day: date, hour: int, minute: int, tz: ZoneInfo) -> int:
    return ms(datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz))


def weekdays(ts0: int, ts1: int) -> Iterator[date]:
    d = datetime.fromtimestamp(ts0 / 1000, UTC).date() - timedelta(days=4)
    end = datetime.fromtimestamp(ts1 / 1000, UTC).date() + timedelta(days=4)
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


# ---------------------------------------------------------------- data


@dataclass
class Market:
    sym: str
    ts: np.ndarray
    raw_bid: np.ndarray
    bid: np.ndarray  # execution quotes (spread stress applied when asked)
    ask: np.ndarray
    gaps: list[tuple[int, int]]
    closures: list[tuple[int, int]] = field(default_factory=list)  # HOLIDAY_CLOSURE records
    gap_ticks: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        out = []
        for a, b in self.gaps:
            k = int(np.searchsorted(self.ts, b, "left"))
            if 0 < k < len(self.ts) and self.ts[k - 1] <= a:
                out.append(k)
        self.gap_ticks = np.array(sorted(set(out)), dtype=np.int64)

    def in_gap(self, k: int) -> bool:
        i = int(np.searchsorted(self.gap_ticks, k))
        return i < len(self.gap_ticks) and int(self.gap_ticks[i]) == k

    def next_gap_tick(self, k: int) -> int:
        i = int(np.searchsorted(self.gap_ticks, k))
        return int(self.gap_ticks[i]) if i < len(self.gap_ticks) else len(self.ts)

    def gap_between(self, a: int, b: int) -> bool:
        return any(s <= b and e >= a for s, e in self.gaps)

    def idx(self, t: int, side: str = "left") -> int:
        return int(np.searchsorted(self.ts, t, side))  # type: ignore[call-overload]


def widen(bid: np.ndarray, ask: np.ndarray, num: int, den: int) -> tuple[np.ndarray, np.ndarray]:
    """Spread x num/den, symmetric around mid, whole points, the odd point goes to the ask."""
    s = ask - bid
    new = (2 * num * s + den) // (2 * den)
    b = bid - (new - s) // 2
    return b, b + new


def load(root: Path, sym: str, first: str, last: str, catalog: str, stress: bool) -> Market:
    import pyarrow.parquet as pq

    cols: list[list[np.ndarray]] = [[], [], []]
    for p in sorted((root / "curated" / "exness" / sym).glob("*.parquet")):
        if first <= p.stem <= last:
            t = pq.read_table(p, columns=["ts", "bid_i", "ask_i"])
            cols[0].append(t["ts"].to_numpy().astype("datetime64[ms]").astype(np.int64))
            cols[1].append(t["bid_i"].to_numpy().astype(np.int32))
            cols[2].append(t["ask_i"].to_numpy().astype(np.int32))
    ts = np.concatenate(cols[0])
    cols[0].clear()
    raw = np.concatenate(cols[1])
    cols[1].clear()
    ask = np.concatenate(cols[2])
    cols[2].clear()
    if not bool(np.all(ts[1:] >= ts[:-1])):
        raise ValueError("ticks are not in time order")
    bid = raw
    if stress:
        bid, ask = widen(raw, ask, 3, 2)
    cat = json.loads((root / "reports" / catalog).read_text(encoding="utf-8"))["gaps"]
    own = [g for g in cat if g["symbol"] == sym]
    gaps = [(g["start_ms"], g["end_ms"]) for g in own if g["kind"] in BLOCKING]
    closures = [(g["start_ms"], g["end_ms"]) for g in own if g["kind"] == "HOLIDAY_CLOSURE"]
    return Market(sym, ts, raw, bid, ask, gaps, closures)


@dataclass
class Bars:
    start: np.ndarray  # index of the first tick of each bar
    o: np.ndarray
    h: np.ndarray
    low: np.ndarray
    c: np.ndarray
    close_edge: np.ndarray  # scheduled close time of the bar, ms

    def __len__(self) -> int:
        return len(self.start)


def make_bars(m: Market, edges: np.ndarray) -> Bars:
    pos = np.searchsorted(m.ts, edges, "left")
    keep = np.flatnonzero(np.diff(np.append(pos, len(m.ts))) > 0)
    start = pos[keep]
    end = np.append(start[1:], len(m.ts)) - 1
    nxt = np.append(edges[1:], edges[-1] * 2 - edges[-2])
    b = m.raw_bid
    return Bars(
        start,
        b[start].astype(np.int64),
        np.maximum.reduceat(b, start).astype(np.int64),
        np.minimum.reduceat(b, start).astype(np.int64),
        b[end].astype(np.int64),
        nxt[keep],
    )


def intraday_edges(m: Market, minutes: int) -> np.ndarray:
    tf = minutes * 60_000
    return np.arange(int(m.ts[0]) // tf * tf, int(m.ts[-1]) + tf, tf, dtype=np.int64)


def ny_close_edges(m: Market, weekend: bool = False) -> np.ndarray:
    """17:00 New York on Monday..Friday: the bar after Friday 17:00 is the Monday bar.

    weekend=True copies the old wave 1 clock, which also cuts at 17:00 on Saturday and Sunday: the hour
    of quotes before Sunday 17:00 (early winter openings) then makes a D1 bar of its own.
    """
    days = list(weekdays(int(m.ts[0]), int(m.ts[-1])))
    if weekend:
        days = sorted({d + timedelta(days=j) for d in days for j in range(3)})
    return np.array([local_ms(d, 17, 0, NY) for d in days], dtype=np.int64)


def true_range(b: Bars) -> np.ndarray:
    pc = b.c[:-1]
    hl = b.h[1:] - b.low[1:]
    tr = np.maximum(hl, np.maximum(abs(b.h[1:] - pc), abs(b.low[1:] - pc)))
    return np.append([0], tr).astype(np.float64)  # TR is undefined on the first bar


def wilder(b: Bars, n: int) -> np.ndarray:
    tr = true_range(b)
    out = np.full(len(b), np.nan)
    if len(b) > n:
        out[n] = tr[1 : n + 1].mean()
        for t in range(n + 1, len(b)):
            out[t] = (out[t - 1] * (n - 1) + tr[t]) / n
    return out


def prev_max(x: np.ndarray, n: int) -> np.ndarray:
    """max(x[t-n..t-1]); the current bar is not included."""
    out = np.full(len(x), np.nan)
    out[n:] = np.lib.stride_tricks.sliding_window_view(x, n)[:-1].max(axis=1)
    return out


def prev_min(x: np.ndarray, n: int) -> np.ndarray:
    return -prev_max(-x, n)


# ---------------------------------------------------------------- account


def first_true(lo: int, hi: int, cond: Callable[[slice], np.ndarray]) -> int:
    step = 1 << 15
    while lo < hi:
        j = min(hi, lo + step)
        hit = cond(slice(lo, j))
        if hit.any():
            return lo + int(hit.argmax())
        lo, step = j, min(step * 4, 1 << 21)
    return hi


@dataclass
class Trade:
    side: int
    i: int
    entry: int
    sl: int
    tp: int | None
    lots: float
    x: int = -1  # exit tick
    exit: int = 0
    why: str = ""
    swap: float = 0.0
    pnl: float = 0.0
    note: str = ""


class Account:
    def __init__(self, m: Market, trade_from: int) -> None:
        self.m, self.spec, self.trade_from = m, INST[m.sym], trade_from
        self.balance = 10_000.0
        self.trades: list[Trade] = []
        self.skips: Counter[str] = Counter()
        days = list(weekdays(int(m.ts[0]), int(m.ts[-1])))
        self.roll = np.array([local_ms(d, 17, 0, NY) for d in days], dtype=np.int64)
        self.weight = np.cumsum([0] + [3 if d.weekday() == 2 else 1 for d in days])

    def size(self, dist: int) -> float:
        cents = int(Fraction(self.balance) / 100 / Fraction(dist * self.spec.pv).limit_denominator(10**6) * 100)
        return min(cents / 100, 200.0)

    def enter(
        self, k: int, side: int, sl: int, tp: int | None, *, gap: bool | None = None, l3: int | None = None
    ) -> Trade | None:
        """Market entry at tick k. Reasons are checked in the documented order."""
        m = self.m
        bid, ask = int(m.bid[k]), int(m.ask[k])
        fill = ask if side > 0 else bid
        dist = (fill - sl) * side
        why = ""
        if m.ts[k] < self.trade_from:
            why = "WARMUP_DATA"
        elif k >= len(m.ts) - 1:
            why = "LAST_TICK"
        elif m.in_gap(k) if gap is None else gap:
            why = "GAP"
        elif l3 is not None and l3 < 15 * self.spec.s_med:
            why = "COST"
        elif (
            dist <= 0
            or (bid <= sl if side > 0 else ask >= sl)
            or (tp is not None and (fill - tp) * side >= 0)
        ):
            why = "BEYOND_LEVEL"
        else:
            lots = self.size(dist)
            if lots < 0.01:
                why = "SIZE"
            elif lots * self.spec.contract * fill * self.spec.point / 100 > self.balance:
                why = "MARGIN"
        if why:
            self.skips[why] += 1
            return None
        return Trade(side, k, fill, sl, tp, lots)

    def protective(self, t: Trade, hi: int) -> tuple[int, str]:
        """First tick after entry where the stop or the target is reached; hi when none before hi."""
        m, sl, tp = self.m, t.sl, t.tp
        if t.side > 0:
            q = m.bid
            x = first_true(
                t.i + 1, hi, lambda s: (q[s] <= sl) if tp is None else ((q[s] <= sl) | (q[s] >= tp))
            )
            stopped = x < hi and q[x] <= sl
        else:
            q = m.ask
            x = first_true(
                t.i + 1, hi, lambda s: (q[s] >= sl) if tp is None else ((q[s] >= sl) | (q[s] <= tp))
            )
            stopped = x < hi and q[x] >= sl
        return x, ("" if x >= hi else "SL" if stopped else "TP")

    def close(self, t: Trade, x: int, why: str) -> None:
        m = self.m
        if x >= len(m.ts):
            x, why = len(m.ts) - 1, "END"
        t.x, t.why = x, why
        market = int(m.bid[x] if t.side > 0 else m.ask[x])
        t.exit = t.tp if why == "TP" and t.tp is not None else market
        a, b = np.searchsorted(self.roll, [m.ts[t.i], m.ts[x]], "right")
        rate = self.spec.swap_long if t.side > 0 else self.spec.swap_short
        t.swap = rate * float(self.weight[b] - self.weight[a]) * t.lots * self.spec.pv
        t.pnl = t.side * (t.exit - t.entry) * t.lots * self.spec.pv + t.swap
        self.balance += t.pnl
        self.trades.append(t)


# ---------------------------------------------------------------- 1. Turtle System 1, D1


def turtle_spec(a: Account, hours: int = 24, *, weekend_bars: bool = False) -> None:
    """Spec V1: close beyond the 20-bar channel, exit on a close beyond the 10-bar channel, 2 ATR stop."""
    m = a.m
    b = make_bars(m, ny_close_edges(m, weekend_bars) if hours == 24 else intraday_edges(m, hours * 60))
    hi20, lo20, hi10, lo10 = prev_max(b.h, 20), prev_min(b.low, 20), prev_max(b.h, 10), prev_min(b.low, 10)
    atr = wilder(b, 20)
    pos: Trade | None = None
    stop_at, n = 0, len(m.ts)
    for t in range(99, len(b) - 1):
        f, c = int(b.start[t + 1]), b.c[t]
        if pos and stop_at < f:
            a.close(pos, stop_at, "SL")
            pos = None
        sig = 1 if c > hi20[t] else -1 if c < lo20[t] else 0
        if pos:
            out = c < lo10[t] if pos.side > 0 else c > hi10[t]
            if not out:
                if stop_at == f:
                    a.close(pos, f, "SL")
                    pos = None
                continue  # a signal formed while a position is open is ignored
            reverse = sig == -pos.side
            a.close(pos, f, "SL" if stop_at == f else "CHANNEL")
            pos = None
            if not reverse:
                continue
        if sig:
            d = rhu(2 * atr[t])
            fill = int(m.ask[f] if sig > 0 else m.bid[f])
            pos = a.enter(f, sig, fill - sig * d, None)
            if pos:
                stop_at, _ = a.protective(pos, n)
    if pos:
        a.close(pos, stop_at, "SL")


def turtle_source(a: Account, *, skip_rule: bool, pyramid: bool) -> None:
    """Faith, Original Turtle Rules: breakouts and exits traded during the day, at the level.

    skip_rule: ignore a 20-day breakout when the last one (taken or not) won; 55-day failsafe.
    pyramid: add a unit every N/2 up to four, stops of all units at 2N from the newest unit.
    """
    m = a.m
    b = make_bars(m, ny_close_edges(m))
    ch = {n: (prev_max(b.h, n), prev_min(b.low, n)) for n in (10, 20, 55)}
    atr = wilder(b, 20)
    last_won = False
    ghost: tuple[int, int, int] | None = None  # side, entry, stop: every 20-day breakout
    skipped = False  # True while a skipped breakout still waits for its one 55-day failsafe entry
    cap = 4 if pyramid else 1
    units: list[Trade] = []

    def levels(n: int, d: int) -> tuple[int, int]:  # buy-stop and sell-stop price for day d
        return int(ch[n][0][d - 1]) + 1, int(ch[n][1][d - 1]) - 1

    def open_unit(k: int, side: int, d: int) -> None:
        fill = int(m.ask[k] if side > 0 else m.bid[k])
        t = a.enter(k, side, fill - side * rhu(2 * atr[d - 1]), None, gap=False)
        if t:
            units.append(t)
            for u in units:
                u.sl = t.sl

    def close_all(k: int, why: str) -> None:
        nonlocal cap
        for u in units:
            a.close(u, k, why)
        units.clear()
        cap = 4 if pyramid else 1

    for d in range(100, len(b)):
        k, end = int(b.start[d]), int(b.start[d + 1]) if d + 1 < len(b) else len(m.ts)
        up20, dn20 = levels(20, d)
        up55, dn55 = levels(55, d)
        up10, dn10 = levels(10, d)
        while k < end:
            tests: list[Callable[[slice], np.ndarray]] = []
            if ghost:
                gs, _, gstop = ghost
                lvl = max(gstop, dn10) if gs > 0 else min(gstop, up10)
                tests.append((lambda s, v=lvl: m.bid[s] <= v) if gs > 0 else (lambda s, v=lvl: m.ask[s] >= v))
            else:
                tests.append(lambda s: (m.ask[s] >= up20) | (m.bid[s] <= dn20))
            if units:
                u = units[-1]
                lvl = max(u.sl, dn10) if u.side > 0 else min(u.sl, up10)
                tests.append((lambda s, v=lvl: m.bid[s] <= v) if u.side > 0 else (lambda s, v=lvl: m.ask[s] >= v))
                if len(units) < cap:
                    add = u.entry + u.side * rhu(atr[d - 1] / 2)
                    tests.append((lambda s, v=add: m.ask[s] >= v) if u.side > 0 else (lambda s, v=add: m.bid[s] <= v))
            elif skipped and ghost:
                tests.append(lambda s: (m.ask[s] >= up55) | (m.bid[s] <= dn55))
            k = first_true(k, end, lambda s: np.logical_or.reduce([f(s) for f in tests]))
            if k >= end:
                break
            bid, ask = int(m.bid[k]), int(m.ask[k])
            if units:
                u = units[-1]
                q = bid if u.side > 0 else ask
                if (q - u.sl) * u.side <= 0:
                    close_all(k, "SL")
                elif (q <= dn10) if u.side > 0 else (q >= up10):
                    close_all(k, "CHANNEL")
                elif len(units) < cap:
                    p = ask if u.side > 0 else bid
                    if (p - u.entry) * u.side >= rhu(atr[d - 1] / 2):
                        before = len(units)
                        open_unit(k, u.side, d)
                        if len(units) == before:
                            cap = before  # no margin for another unit
            if ghost:
                gs, ge, gstop = ghost
                q = bid if gs > 0 else ask
                if (q - gstop) * gs <= 0:
                    ghost, last_won, skipped = None, False, False
                elif (q <= dn10) if gs > 0 else (q >= up10):
                    ghost, last_won, skipped = None, (q - ge) * gs > 0, False
                elif skipped and not units and (ask >= up55 or bid <= dn55):
                    open_unit(k, 1 if ask >= up55 else -1, d)
                    skipped = False
            else:
                side = 1 if ask >= up20 else -1 if bid <= dn20 else 0
                if side:
                    fill = ask if side > 0 else bid
                    ghost = (side, fill, fill - side * rhu(2 * atr[d - 1]))
                    skipped = skip_rule and last_won
                    if not units and (not skipped or ask >= up55 or bid <= dn55):
                        open_unit(k, side, d)
                        skipped = False
            k += 1
    if units:
        close_all(len(m.ts), "END")


# ---------------------------------------------------------------- 2. Breakout Targets, H1


def pivot(x: np.ndarray, w: int, tie: str) -> np.ndarray:
    """x[p] is a pivot high over [p-w, p+w]. tie=strict: unique maximum; tie=last/first: which equal bar wins."""
    v = np.lib.stride_tricks.sliding_window_view(x, 2 * w + 1)
    c, left, right = v[:, w], v[:, :w].max(axis=1), v[:, w + 1 :].max(axis=1)
    ok = {
        "strict": (c > left) & (c > right),
        "last": (c >= left) & (c > right),
        "first": (c > left) & (c >= right),
    }[tie]
    out = np.zeros(len(x), dtype=bool)
    out[w : len(x) - w] = ok
    return out


def breakout_signals(b: Bars, tie: str = "strict", length: int = 99) -> list[tuple[int, int]]:
    """(bar, side) of every box breakout on a bar close."""
    w = length // 2
    body = abs(b.c - b.o).astype(np.float64)
    wts = np.arange(1, length + 1, dtype=np.float64)
    v1 = np.full(len(b), np.nan)
    v1[length - 1 :] = np.convolve(body, wts[::-1], "valid") / wts.sum()
    v2 = np.full(len(b), np.nan)
    v2[length - 1] = body[:length].mean()
    al = 2 / (length + 1)
    for t in range(length, len(b)):
        v2[t] = al * body[t] + (1 - al) * v2[t - 1]
    ph, pl = pivot(b.h, w, tie), pivot(-b.low, w, tie)
    out: list[tuple[int, int]] = []
    last_h = last_l = -1
    box: list[int] | None = None  # top, bottom, right
    wede = 0
    for t in range(length, len(b)):
        if ph[t - w]:
            last_h = t - w
        if pl[t - w]:
            last_l = t - w
        if box:
            wede = box[2]
        if v1[t] < v2[t] and v1[t - 1] >= v2[t - 1] and last_h >= 0 and last_l >= 0:
            if last_h > last_l:
                s, top, bot = last_h, int(b.h[last_h]), int(b.low[last_h + 1 : t + 1].min())
            else:
                s, top, bot = last_l, int(b.h[last_l + 1 : t + 1].max()), int(b.low[last_l])
            if bot <= b.c[t] <= top and s > wede:
                box = [top, bot, t]
        if box:
            side = 1 if b.c[t] > box[0] else -1 if b.c[t] < box[1] else 0
            if side:
                out.append((t, side))
                box = None
            else:
                box[2] = t
    return out


def breakout_targets(
    a: Account, mult: Fraction, *, minutes: int = 60, tie: str = "strict", replace: bool = False,
    tp_from_close: bool = False,
) -> None:
    """Spec: one position, later breakouts ignored, TP from the fill.

    replace=True: a new breakout closes the old trade and opens the new one (the indicator deletes
    the old entry/SL/TP lines and draws new ones). tp_from_close=True: TP measured from the close.
    """
    m = a.m
    b = make_bars(m, intraday_edges(m, minutes))
    atr, n = wilder(b, 14), len(m.ts)
    pos: Trade | None = None
    x, why = 0, ""
    for t, side in breakout_signals(b, tie):
        if t < 494 or t + 1 >= len(b):
            continue
        f = int(b.start[t + 1])
        if pos and x < f:
            a.close(pos, x, why)
            pos = None
        if pos:
            if not replace:
                a.skips["POSITION_OPEN"] += 1
                if x == f:
                    a.close(pos, x, why)
                    pos = None
                continue
            a.close(pos, f, why if x == f else "REPLACED")
            pos = None
        ref = int(b.low[t] if side > 0 else b.h[t])
        sl = ref - side * rhu(5 * atr[t])
        fill = int(b.c[t]) if tp_from_close else int(m.ask[f] if side > 0 else m.bid[f])
        pos = a.enter(f, side, sl, fill + side * rhu(mult * abs(fill - sl)))
        if pos:
            x, why = a.protective(pos, n)
    if pos:
        a.close(pos, x, why)


# ---------------------------------------------------------------- 3. Smart NR, M15


@dataclass
class Setups:
    bar: np.ndarray  # bars where a new setup appears
    n: np.ndarray  # chosen window length
    count_now: int  # bars where any setup is present


def nr_ranges(b: Bars) -> np.ndarray:
    r = np.full((21, len(b)), np.iinfo(np.int64).max // 4, dtype=np.int64)
    for n in range(2, 21):
        v = np.lib.stride_tricks.sliding_window_view
        r[n, n - 1 :] = v(b.h, n).max(axis=1) - v(b.low, n).min(axis=1)
    return r


def nr_setups(b: Bars, look: int = 20) -> Setups:
    """Written meaning: the n-bar range is below each of the previous 20 n-bar ranges."""
    r = nr_ranges(b)
    big = 99
    rank = np.full((21, len(b)), big)
    for n in range(2, 21):
        is_nr = r[n] < prev_min(r[n].astype(np.float64), look)
        up = np.zeros(len(b), dtype=np.int64)
        up[1:] = r[n, :-1] <= r[n, 1:]
        cnt = np.cumsum(up)
        cnt[look:] = cnt[look:] - cnt[:-look]
        is_nr[: 2 * look] = False
        rank[n, is_nr] = cnt[is_nr]
    now = (rank < big).any(axis=0)
    new = now.copy()
    new[1:] &= ~now[:-1]
    bar = np.flatnonzero(new)
    return Setups(bar, rank[:, bar].argmin(axis=0), int(now.sum()))


def nr_setups_pine_loop(b: Bars, look: int = 20) -> Setups:
    """The same script under Pine's documented loop rule.

    A call written inside a loop keeps ONE local series. On each bar only its last value is stored,
    so r[1] inside isNR() is the 20-bar range of the previous bar for every n.
    """
    r = nr_ranges(b)
    floor20 = prev_min(r[20].astype(np.float64), look)
    now = np.zeros(len(b), dtype=bool)
    length = np.zeros(len(b), dtype=np.int64)
    prev_r: int | None = None
    conds: list[int] = []
    for t in range(2 * look, len(b)):
        hit = [n for n in range(2, 21) if r[n, t] < floor20[t]]
        if not hit:
            continue
        now[t] = True
        flags = [int(prev_r is not None and prev_r <= r[n, t]) for n in hit]
        length[t] = hit[int(np.argmin(flags))]
        conds.append(flags[-1])
        prev_r = int(r[hit[-1], t])
    new = now.copy()
    new[1:] &= ~now[:-1]
    bar = np.flatnonzero(new)
    return Setups(bar, length[bar], int(now.sum()))


def ema_first(x: np.ndarray, n: int) -> np.ndarray:
    out = np.empty(len(x))
    out[0] = x[0]
    al = 2 / (n + 1)
    for t in range(1, len(x)):
        out[t] = al * x[t] + (1 - al) * out[t - 1]
    return out


def nr_spec(a: Account, *, minutes: int = 15, pine_loop: bool = False, stale_ok: bool = True) -> Setups:
    """Spec, HARD stop, no expiry. The box is a virtual stop order from the bar after the setup.

    stale_ok=False: a box whose level was crossed while another position was open is used up at that
    moment, as in the script, instead of filling at the market when the position closes.
    """
    m = a.m
    b = make_bars(m, intraday_edges(m, minutes))
    su = nr_setups_pine_loop(b) if pine_loop else nr_setups(b)
    ema = ema_first(b.c.astype(np.float64), 200)
    n_ticks = len(m.ts)
    free_at, last_bar = 0, -(10**9)
    keep = [(int(t), int(n)) for t, n in zip(su.bar, su.n, strict=True) if 999 <= t < len(b) - 1]
    for j, (t, n) in enumerate(keep):
        f = int(b.start[t + 1])
        end = int(b.start[keep[j + 1][0] + 1]) if j + 1 < len(keep) else n_ticks
        if m.in_gap(f):
            a.skips["GAP"] += 1
            continue
        end = min(end, m.next_gap_tick(f))
        side = 1 if b.c[t] > ema[t] else -1 if b.c[t] < ema[t] else 0
        if not side:
            continue
        top, bot = int(b.h[t - n + 1 : t + 1].max()), int(b.low[t - n + 1 : t + 1].min())
        lvl = top if side > 0 else bot

        def touch(s: slice, side: int = side, lvl: int = lvl) -> np.ndarray:
            return m.ask[s] >= lvl if side > 0 else m.bid[s] <= lvl

        lo = max(f, free_at)
        stale = lo > f and first_true(f, min(lo, end), touch) < min(lo, end)
        if stale and not stale_ok:
            a.skips["USED_WHILE_OPEN"] += 1
            continue
        if lo >= end:
            continue
        k = first_true(lo, end, touch)
        if k >= end:
            continue
        bar = int(np.searchsorted(b.start, k, "right")) - 1
        if m.ts[k] >= a.trade_from and k < n_ticks - 1 and t - n + 1 <= last_bar + 50:
            a.skips["OVERLAP"] += 1
            continue
        rng = max(top - bot, 1)
        pos = a.enter(k, side, bot if side > 0 else top, lvl + side * 2 * rng, gap=False)
        if pos:
            pos.note = "stale" if stale else ""
            last_bar = bar
            x, why = a.protective(pos, n_ticks)
            a.close(pos, x, why)
            free_at = x if x < n_ticks else n_ticks
    return su


def nr_bar_close(a: Account, *, pine_loop: bool = False) -> None:
    """The indicator as drawn, made tradable the usual way: signal on the bar close, order on the next tick.

    The trigger may come on the setup bar itself and the trend filter uses the trigger bar's close.
    """
    m = a.m
    b = make_bars(m, intraday_edges(m, 15))
    su = nr_setups_pine_loop(b) if pine_loop else nr_setups(b)
    ema = ema_first(b.c.astype(np.float64), 200)
    new = dict(zip(su.bar.tolist(), su.n.tolist(), strict=True))
    pend: tuple[int, int, int] | None = None
    end_bar, free_at = -(10**9), 0
    for t in range(999, len(b) - 1):
        if t in new:
            left = t - new[t] + 1
            pend = (int(b.h[left : t + 1].max()), int(b.low[left : t + 1].min()), left)
        if not pend:
            continue
        top, bot, left = pend
        side = 1 if b.h[t] >= top and b.c[t] > ema[t] else -1 if b.low[t] <= bot and b.c[t] < ema[t] else 0
        if not side:
            continue
        pend = None
        if left <= end_bar:
            continue
        end_bar = t + 50
        f = int(b.start[t + 1])
        if f <= free_at:
            a.skips["POSITION_OPEN"] += 1
            continue
        lvl, rng = (top if side > 0 else bot), max(top - bot, 1)
        pos = a.enter(f, side, bot if side > 0 else top, lvl + side * 2 * rng)
        if pos:
            x, why = a.protective(pos, len(m.ts))
            a.close(pos, x, why)
            free_at = x


# ---------------------------------------------------------------- calendar for F2, F3, F4


def nth(year: int, month: int, wd: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(wd - d.weekday()) % 7 + 7 * (n - 1))
    return d


def easter(y: int) -> date:
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    r = (32 + 2 * e + 2 * i - h - k) % 7
    q = (a + 11 * h + 22 * r) // 451
    mth, day = divmod(h + r - 7 * q + 114, 31)
    return date(y, mth, day + 1)


def us_early(y: int) -> set[date]:
    """Rule-based US early closes used for gold only."""
    last_may = date(y, 5, 31)
    thanks = nth(y, 11, 3, 4)
    july4 = date(y, 7, 4)
    july4 += timedelta(days={5: -1, 6: 1}.get(july4.weekday(), 0))
    return {
        nth(y, 1, 0, 3), nth(y, 2, 0, 3), last_may - timedelta(days=last_may.weekday()),
        july4, nth(y, 9, 0, 1), thanks, thanks + timedelta(days=1), date(y, 12, 24), date(y, 12, 31),
    }  # fmt: skip


def exit_ms(sym: str, d: date) -> int:
    """min(20:45 UTC, scheduled close - 15 minutes)."""
    cap = ms(datetime(d.year, d.month, d.day, 20, 45, tzinfo=UTC))
    if sym == "XAUUSD":
        h, mi = (12, 0) if d in us_early(d.year) else (16, 58)
    elif (d.month, d.day) in {(12, 24), (12, 31)}:
        h, mi = 15, 0
    elif d.weekday() == 4:
        h, mi = 16, 59
    else:
        return cap
    return min(cap, local_ms(d, h, mi, NY) - 15 * 60_000)


def closed_day(sym: str, d: date) -> bool:
    if (d.month, d.day) in {(12, 25), (1, 1)}:
        return True
    return sym == "XAUUSD" and d == easter(d.year) - timedelta(days=2)


def cut_by_closure(m: Market, d: date) -> bool:
    """TQ-4 (D-097): a recorded holiday closure touches [London 08:00, exit] of this day."""
    t0, end = local_ms(d, 8, 0, LONDON), exit_ms(m.sym, d)
    return any(s < end and e > t0 for s, e in m.closures)


def session_days(a: Account, tq4: bool = True) -> list[date]:
    m = a.m
    days = [d for d in weekdays(int(m.ts[0]), int(m.ts[-1])) if not closed_day(m.sym, d)]
    return [d for d in days if not (tq4 and cut_by_closure(m, d))]


def median20(hist: list[int]) -> int:
    s = sorted(hist[-20:])
    return rhu(Fraction(s[9] + s[10], 2))


# ---------------------------------------------------------------- 4. F2 London first hour momentum


def f2(a: Account, k_mult: Fraction, *, tq4: bool = True) -> None:
    m, n = a.m, len(a.m.ts)
    hist: list[int] = []
    free_at = -1
    for d in session_days(a, tq4):
        t0, t1 = local_ms(d, 8, 0, LONDON), local_ms(d, 9, 0, LONDON)
        i0, i1 = m.idx(t0), m.idx(t1)
        if len(np.unique(m.ts[i0:i1] // 60_000)) < 50:
            a.skips["THIN"] += 1
            continue
        w = m.raw_bid[i0:i1]
        rng = int(w.max()) - int(w.min())
        warm = len(hist) >= 20
        m20 = median20(hist) if warm else 0
        hist.append(rng)
        p0, p1 = m.idx(t0, "right") - 1, m.idx(t1, "right") - 1
        if not warm or p0 < 0:
            continue
        r = int(m.raw_bid[p1]) - int(m.raw_bid[p0])
        if r == 0 or abs(r) < k_mult * m20:
            continue
        e = p1 + 1
        if e >= n or m.ts[e] - t1 > MIN5 or t0 - m.ts[p0] > MIN5:
            a.skips["LATE"] += 1
            continue
        if e <= free_at:
            a.skips["POSITION_OPEN"] += 1
            continue
        side = 1 if r > 0 else -1
        fill = int(m.ask[e] if side > 0 else m.bid[e])
        gap = m.gap_between(t0 - MIN5, int(m.ts[e]))
        pos = a.enter(e, side, fill - side * m20, None, gap=gap, l3=m20)
        if pos:
            q = m.idx(exit_ms(m.sym, d))
            x, why = a.protective(pos, min(q + 1, n))
            a.close(pos, x if why else q, why or "TIME")
            free_at = pos.x


# ---------------------------------------------------------------- 5. F3 session over-extension reversal


def f3(a: Account, mult: Fraction) -> None:
    m, n = a.m, len(a.m.ts)
    hist: list[int] = []
    for d in session_days(a):
        t0 = local_ms(d, 8, 0, LONDON)
        t6 = t0 + 6 * 3_600_000
        i0, i6 = m.idx(t0), m.idx(t6)
        full = len(np.unique(m.ts[i0:i6] // 60_000)) >= 300
        warm = len(hist) >= 20
        m20 = median20(hist) if warm else 0
        if full:
            w = m.raw_bid[i0:i6]
            hist.append(int(w.max()) - int(w.min()))
        p0 = m.idx(t0, "right") - 1
        if not warm or p0 < 0:
            continue
        if t0 - m.ts[p0] > MIN5:
            a.skips["LATE"] += 1
            continue
        o = int(m.raw_bid[p0])
        thr = -((-mult * m20) // 1)  # ceil
        up, dn = int(o + thr), int(o - thr)
        e = first_true(p0 + 1, i6, lambda s, up=up, dn=dn: (m.raw_bid[s] >= up) | (m.raw_bid[s] <= dn))
        if e >= i6:
            continue
        side = -1 if m.raw_bid[e] >= up else 1
        dist = rhu(mult * m20 / 2)
        fill = int(m.ask[e] if side > 0 else m.bid[e])
        gap = m.gap_between(t0 - MIN5, int(m.ts[e]))
        pos = a.enter(e, side, fill - side * dist, o, gap=gap, l3=dist)
        if pos:
            q = m.idx(exit_ms(m.sym, d))
            x, why = a.protective(pos, min(q + 1, n))
            a.close(pos, x if why else q, why or "TIME")


# ---------------------------------------------------------------- 6. F4 weekly trend


def f4(a: Account, look: int, *, old_table: bool = False) -> None:
    """old_table=True copies three habits of the old engines, to prove where the differences come from:
    a day cut short by a holiday closure has no bar of its own (its ticks go into the next bar), a tick
    exactly on 17:00 New York belongs to the closing bar, and a blocking gap anywhere in
    [close - 5 min, entry] cancels the entry."""
    m, n = a.m, len(a.m.ts)
    edges = ny_close_edges(m)
    if old_table:
        days = [datetime.fromtimestamp(e / 1000, NY).date() for e in edges.tolist()]
        full = [m.sym == "XAUUSD" and d == easter(d.year) - timedelta(days=2) for d in days]
        cut = [cut_by_closure(m, d) for d in days]
        edges = edges[~(np.array(cut) | np.array(full))] + 1
    b = make_bars(m, edges)
    atr = wilder(b, 20)
    free_at = -1
    day = [datetime.fromtimestamp(e / 1000, NY).date() for e in b.close_edge.tolist()]

    pause = 62 * 60_000 if m.sym == "XAUUSD" else 0  # gold daily break ends 18:02 New York

    def reopen(t: int) -> int:
        return m.idx(int(b.close_edge[t]) + pause, "left" if pause or old_table else "right")

    def holiday(d: date) -> bool:
        if closed_day(m.sym, d) or (d.month, d.day) in {(12, 24), (12, 31)}:
            return True
        return m.sym == "XAUUSD" and d in us_early(d.year)

    for t in range(max(look, 20), len(b) - 1):
        if day[t].weekday() > 2:
            continue
        r = int(b.c[t] - b.c[t - look])
        e = reopen(t)
        if r == 0 or e >= n or e <= free_at:
            continue
        friday = day[t] + timedelta(days=4 - day[t].weekday())
        if any(holiday(day[t] + timedelta(days=j)) for j in range(1, (friday - day[t]).days + 1)):
            a.skips["HOLIDAY_WEEK"] += 1
            continue
        if m.ts[e] - b.close_edge[t] - pause > MIN5:
            a.skips["LATE"] += 1
            continue
        side = 1 if r > 0 else -1
        dist = rhu(2 * atr[t])
        fill = int(m.ask[e] if side > 0 else m.bid[e])
        gap = m.gap_between(int(b.close_edge[t]) - MIN5, int(m.ts[e])) if old_table else None
        pos = a.enter(e, side, fill - side * dist, None, l3=dist, gap=gap)
        if not pos:
            continue
        q, why_q = m.idx(exit_ms(m.sym, friday)), "TIME"
        for u in range(t + 1, len(b) - 1):
            if day[u] >= friday:
                break
            if (int(b.c[u]) - int(b.c[u - look])) * side < 0:
                q, why_q = reopen(u), "SIGNAL"
                break
        x, why = a.protective(pos, min(q + 1, n))
        a.close(pos, x if why else q, why or why_q)
        free_at = pos.x


# ---------------------------------------------------------------- run

H = Fraction(1, 2)
Rule = Callable[[Account], object]
V1, V31 = "gaps_catalog.json", "gaps_catalog_v3_1.json"
JOBS: dict[str, tuple[str, str, bool, dict[str, Rule]]] = {
    "T-TURTLE-D1-XAUUSD": ("XAUUSD", V1, False, {
        "spec": turtle_spec,
        "source-intraday": lambda a: turtle_source(a, skip_rule=False, pyramid=False),
        "source-intraday-skip": lambda a: turtle_source(a, skip_rule=True, pyramid=False),
        "source-full": lambda a: turtle_source(a, skip_rule=True, pyramid=True),
    }),
    "F3-XAUUSD-m1.5": ("XAUUSD", V31, True, {"spec": lambda a: f3(a, Fraction(3, 2))}),
    "T-BREAKOUT_TARGETS-H1-TP1-GBPUSD": ("GBPUSD", V1, False, {
        "spec": lambda a: breakout_targets(a, H),
        "tie-last": lambda a: breakout_targets(a, H, tie="last"),
        "tie-first": lambda a: breakout_targets(a, H, tie="first"),
        "source-replace": lambda a: breakout_targets(a, H, replace=True),
        "source-full": lambda a: breakout_targets(a, H, replace=True, tp_from_close=True),
    }),
    "F2-GBPUSD-k1.0": ("GBPUSD", V31, True, {
        "spec": lambda a: f2(a, Fraction(1)),
        "without-TQ4": lambda a: f2(a, Fraction(1), tq4=False),
    }),
    "F4-GBPUSD-N60": ("GBPUSD", V31, True, {
        "spec": lambda a: f4(a, 60),
        "old-day-table": lambda a: f4(a, 60, old_table=True),
    }),
    "T-NR-M15-INF-HARD-EURUSD": ("EURUSD", V1, False, {
        "spec": nr_spec,
        "no-stale-fill": lambda a: nr_spec(a, stale_ok=False),
        "source-bar-close": nr_bar_close,
        "pine-loop": lambda a: nr_spec(a, pine_loop=True),
        "pine-loop-bar-close": lambda a: nr_bar_close(a, pine_loop=True),
    }),
}  # fmt: skip


def sibling_jobs() -> dict[str, tuple[str, str, bool, dict[str, Rule]]]:
    """The other registered trials that the same six rules cover (57 of the 96 in total)."""
    out: dict[str, tuple[str, str, bool, dict[str, Rule]]] = {}
    for s in INST:
        for tf, h in (("D1", 24), ("H4", 4)):
            rules: dict[str, Rule] = {"spec": lambda a, h=h: turtle_spec(a, h)}
            if tf == "D1":
                rules["old-weekend-bars"] = lambda a: turtle_spec(a, weekend_bars=True)
            out[f"T-TURTLE-{tf}-{s}"] = (s, V1, False, rules)
        for tf, mi in (("H1", 60), ("M15", 15)):
            out[f"T-NR-{tf}-INF-HARD-{s}"] = (s, V1, False, {"spec": lambda a, mi=mi: nr_spec(a, minutes=mi)})
            for i in (1, 2, 3):
                rule: Rule = lambda a, i=i, mi=mi: breakout_targets(a, Fraction(i, 2), minutes=mi)  # noqa: E731
                out[f"T-BREAKOUT_TARGETS-{tf}-TP{i}-{s}"] = (s, V1, False, {"spec": rule})
        for i in (1, 2, 3):
            out[f"F2-{s}-k{i / 2}"] = (s, V31, True, {"spec": lambda a, i=i: f2(a, Fraction(i, 2))})
            out[f"F3-{s}-m{(i + 1) / 2}"] = (s, V31, True, {"spec": lambda a, i=i: f3(a, Fraction(i + 1, 2))})
        for look in (10, 20, 60):
            out[f"F4-{s}-N{look}"] = (s, V31, True, {
                "spec": lambda a, n=look: f4(a, n),
                "old-day-table": lambda a, n=look: f4(a, n, old_table=True),
            })  # fmt: skip
    return out


def pf(pnl: list[float]) -> float:
    loss = -sum(p for p in pnl if p < 0)
    return sum(p for p in pnl if p > 0) / loss if loss else float("inf")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--symbol", choices=sorted(INST), required=True)
    ap.add_argument("--first", default="2016-10")
    ap.add_argument("--last", default="2021-12")
    ap.add_argument("--trade-from", default="2017-04-01")
    ap.add_argument("--siblings", action="store_true", help="all registered trials the six rules cover")
    arg = ap.parse_args()
    arg.out.mkdir(parents=True, exist_ok=True)
    start = ms(datetime.fromisoformat(arg.trade_from).replace(tzinfo=UTC))
    chosen = sibling_jobs() if arg.siblings else JOBS
    jobs = sorted(((j, v) for j, v in chosen.items() if v[0] == arg.symbol), key=lambda x: x[1][2])
    total, done, t0 = sum(len(v[3]) for _, v in jobs), 0, time.monotonic()
    mkt, loaded = None, None
    for trial, (sym, cat, stress, rules) in jobs:
        if loaded != (cat, stress):
            mkt = None  # free the ticks before the next load
            mkt, loaded = load(arg.data, sym, arg.first, arg.last, cat, stress), (cat, stress)
        for name, rule in rules.items():
            a = Account(mkt, start)
            res = rule(a)
            done += 1
            pnl = [t.pnl for t in a.trades]
            row = {
                "trial": trial, "reading": name, "view": "spread x1.5" if stress else "base",
                "trades": len(pnl), "pf": round(pf(pnl), 4), "net": round(sum(pnl), 2),
                "exits": dict(Counter(t.why for t in a.trades)), "skips": dict(a.skips),
                "stale_fills": sum(t.note == "stale" for t in a.trades),
            }  # fmt: skip
            if isinstance(res, Setups):
                row["setup_bars"], row["new_setups"] = res.count_now, len(res.bar)
            (arg.out / f"{trial}.{name}.json").write_text(json.dumps(row, indent=1), encoding="utf-8")
            with (arg.out / f"{trial}.{name}.csv").open("w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["side", "entry_ms", "entry", "sl", "tp", "lots", "exit_ms", "exit", "why", "swap", "pnl", "note"])
                for t in a.trades:
                    w.writerow([t.side, mkt.ts[t.i], t.entry, t.sl, "" if t.tp is None else t.tp, f"{t.lots:.2f}",
                                mkt.ts[t.x], t.exit, t.why, f"{t.swap:.4f}", f"{t.pnl:.4f}", t.note])  # fmt: skip
            el = time.monotonic() - t0
            eta = el / done * (total - done)
            print(f"Progress: {done}/{total} ({100 * done / total:.0f}%) {el:.0f}s ETA {eta:.0f}s {json.dumps(row)}", flush=True)


if __name__ == "__main__":
    main()
