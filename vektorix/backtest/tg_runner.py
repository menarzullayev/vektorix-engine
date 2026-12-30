"""TG channel family: tick replay of 45 trials in the Standard Cent model (prereg-v4 TG spec, sections 4-5). RESEARCH TOOL.

One instrument is one pass over the months; every account (trial x deposit x cost multiple) keeps its own ``RiskGuard``
and carries an open position from month to month, so a chunk boundary neither closes nor revalues anything. The guard
marks every account on the per-minute last quote of the whole window.

Reused unchanged: ``f6_data`` (ticks), the F6 acceptance costs through ``f6_runner`` (S2 + W1 + G90), ``walk_forward``.
Quotes are the Pro ticks with every spread widened x1.6 (``EXNESS_CENT_MODEL.md``). Swap income is refused (F10).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f6_data as fd
from vektorix.backtest import f6_replay as rp
from vektorix.backtest import f6_runner as f6
from vektorix.backtest import tg_signals as sig
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.risk_guard import RiskGuard, ny17_day

I64 = NDArray[np.int64]
N_TRIALS, N_SHARPES = 186, 45
WINDOW = ("2019-04", "2026-10")  # the decision window of the other v4 families
ALLOWED = ("2016-10", "2026-10")
CENT_SPREAD = 1.6
MULTS = wf.COST_MULTS
CAPITALS = (50.0, 100.0)
RISK, LEVERAGE, LOT, MAX_STEPS = 0.01, 100, 0.01, 20_000  # 200 Cent lots
CONTRACT = {"EURUSD": 1_000.0, "GBPUSD": 1_000.0, "XAUUSD": 1.0}  # one Cent lot
DIGITS = {"EURUSD": 5, "GBPUSD": 5, "XAUUSD": 3}
LATE_MS = 5 * sig.MIN_MS


@dataclass
class Chunk:
    """Execution quotes of one month at one cost multiple."""

    ts: I64
    bid: I64
    ask: I64
    blocked: Any  # entry-block mask of the gap stress, or None


@dataclass
class Position:
    pid: str
    side: int
    t: int
    fill: int
    booked: int
    spread: int
    stop: int
    tp: int | None
    exit_ms: int
    soft_stop: bool
    steps: int
    forced: bool
    planned: float
    plan: int


class Account:
    """One trial, one deposit, one cost multiple."""

    def __init__(self, symbol: str, capital: float, costs: cost_model.Costs, quotes: tuple[I64, I64, I64],
                 in_gap: Callable[[int, int], bool] | None = None) -> None:  # fmt: skip
        self.symbol, self.capital, self.costs, self.in_gap = symbol, capital, costs, in_gap
        self.step_value = CONTRACT[symbol] * LOT / 10 ** DIGITS[symbol]
        self.guard = RiskGuard(capital, day_of=ny17_day)
        self.guard.attach_quotes(symbol, *quotes)
        self.trades: list[rp.Trade] = []
        self.skips: list[tuple[int, int, str]] = []
        self.n = 0

    def open(self, c: Chunk, e: int, side: int, stop: float | None, dist: float | None, plan: int, *, price: int | None = None,
             since: int | None = None) -> Position | None:  # fmt: skip
        """Market order on tick ``e`` (or a limit filled at ``price``). ``stop`` level or ``dist`` from the fill, in points."""
        t, bid, ask = int(c.ts[e]), int(c.bid[e]), int(c.ask[e])
        long = side > 0
        spread = ask - bid
        if self.in_gap is not None and e > 0 and self.in_gap((t if since is None else since) - LATE_MS, t):
            return self.skip(plan, t, "SKIPPED_BLOCKED:gap")
        if c.blocked is not None and int(c.blocked[e]):
            return self.skip(plan, t, "SKIPPED_BLOCKED:G90")
        fill = price if price is not None else (ask if long else bid)
        level = int(round(stop)) if stop is not None else fill - side * max(math.ceil(dist or 0), 1)
        d = (fill - level) * side
        if d <= 0 or (price is None and ((bid if long else ask) - level) * side <= 0):
            return self.skip(plan, t, "SKIPPED_BEYOND_LEVEL")
        scale = self.guard.risk_scale(t)
        steps = math.floor(RISK * scale * max(min(self.guard.balance, self.guard.equity), 0.0) / (d * self.step_value) + 1e-9)
        forced, steps = steps < 1, min(max(steps, 1), MAX_STEPS)
        planned = d * steps * self.step_value
        margin = steps * self.step_value * fill / LEVERAGE
        self.n += 1
        pid = f"{self.symbol}-{self.n}"
        ok = self.guard.admit(t, pid, planned, margin)
        if not ok.ok:
            return self.skip(plan, t, f"SKIPPED_RISK:{ok.reason}")
        booked = fill if price is not None else self.costs.exec_price(fill, long, spread)
        self.guard.track(pid, self.symbol, side, booked, steps * self.step_value)
        return Position(pid, side, t, fill, booked, spread, level, None, sig.NEVER, False, steps, forced, planned, plan)

    def skip(self, plan: int, t: int, why: str) -> None:
        self.skips.append((plan, t, why))

    def close(self, c: Chunk, p: Position, j: int, why: str) -> None:
        t = int(c.ts[j])
        long = p.side > 0
        if why == "TP" and p.tp is not None:
            out, booked = p.tp, p.tp  # limit order at its level, no slippage (D-106)
        else:
            out = int(c.bid[j] if long else c.ask[j])
            booked = self.costs.exec_price(out, not long, int(c.ask[j]) - int(c.bid[j]))
        swap = min(self.costs.swap_for(p.side, p.t, t, p.steps, self.step_value, p.fill)[1], 0.0)  # no swap income
        value = p.side * p.steps * self.step_value
        commission = self.costs.commission_usd(p.steps, LOT)
        net = value * (booked - p.booked) + swap - commission
        self.guard.close(t, p.pid, self.guard.balance + net)
        self.trades.append(
            rp.Trade(p.plan, 0, 0, p.t, t, p.side, p.fill, out, p.booked, booked, p.stop, abs(p.fill - p.stop), p.steps,
                     p.forced, why, swap, commission, value * (out - p.fill), net, p.planned, p.spread)
        )  # fmt: skip

    def result(self) -> wf.TrialRun:
        self.guard.finish()
        return wf.TrialRun.from_guard(self.trades, self.guard, quotes_ms=(self.guard._quotes[self.symbol][0],))


def _first(mask: NDArray[np.bool_], i: int) -> int:
    return i + int(mask.argmax()) if mask.any() else -1


def _scan(px: I64, i: int, z: int, level: int, below: bool) -> int:
    """First index in [i, z) at or beyond ``level``; blockwise, so a long quiet month costs one pass."""
    step = 4096
    while i < z:
        k = min(i + step, z)
        j = _first(px[i:k] <= level if below else px[i:k] >= level, i)
        if j >= 0:
            return j
        i, step = k, step * 2
    return -1


class PlanRun:
    """One position at a time over the plans of a trial; ``month`` is called for every month in order."""

    def __init__(self, account: Account, plans: Sequence[sig.Plan]) -> None:
        self.a, self.plans = account, plans
        self.i = 0
        self.began: int | None = None  # plans before the first month are never taken
        self.pos: Position | None = None
        self.free = (-1, False)  # time of the last exit, and whether it was a signal exit

    def month(self, c: Chunk, start: int, end: int) -> None:
        """``start`` .. ``end``: the month; entries only inside it, the open position may stay."""
        ts = c.ts
        self.began = start if self.began is None else self.began
        done = 0  # ticks of this month already scanned for the open position
        while True:
            if self.pos is not None:
                x = self._exit(c, done)
                if x is None:
                    break
                self.free = (int(ts[x[0]]), x[1] == "SIGNAL")
                self.a.close(c, self.pos, *x)
                self.pos, done = None, x[0]
            if self.i >= len(self.plans) or self.plans[self.i].t >= end:
                break
            n, p = self.i, self.plans[self.i]
            self.i += 1
            if p.t < self.began:
                continue
            e = int(np.searchsorted(ts, p.t))
            if p.limit is not None:
                z = int(np.searchsorted(ts, p.expires))
                px = c.ask if p.side > 0 else c.bid
                e = _scan(px, e, z, int(round(p.limit)), p.side > 0)
                if e < 0:
                    self.a.skip(n, p.t, "LIMIT_NOT_REACHED")
                    continue
            if e >= len(ts):
                self.i = n  # the first tick after the signal is in a later month
                break
            if ts[e] < self.free[0] or (ts[e] == self.free[0] and not self.free[1]):
                self.a.skip(n, p.t, "SKIPPED_OPEN_POSITION")
                continue
            now = self.a.guard._now
            if now is not None and ts[e] < now:  # a limit fill later than this plan has already been decided
                self.a.skip(n, p.t, "SKIPPED_OPEN_POSITION")
                continue
            if p.tp_level is not None and (p.tp_level - (p.limit or (c.ask[e] if p.side > 0 else c.bid[e]))) * p.side <= 0:
                self.a.skip(n, p.t, "SKIPPED_BEYOND_LEVEL")
                continue
            pos = self.a.open(c, e, p.side, p.stop_level, p.stop_dist, n,
                              price=None if p.limit is None else int(round(p.limit)), since=None if p.limit is not None else p.t)  # fmt: skip
            if pos is None:
                continue
            d = abs(pos.fill - pos.stop)
            if p.tp_level is not None:
                pos.tp = int(round(p.tp_level))
            elif p.tp_dist is not None or p.tp_r is not None:
                pos.tp = pos.fill + p.side * max(int(round(p.tp_dist if p.tp_dist is not None else p.tp_r * d)), 1)
            pos.exit_ms, pos.soft_stop = p.exit_ms, p.soft_stop
            self.pos, done = pos, e + 1

    def _exit(self, c: Chunk, i: int) -> tuple[int, str] | None:
        p = self.pos
        assert p is not None
        long = p.side > 0
        px = c.bid if long else c.ask
        x = max(int(np.searchsorted(c.ts, p.exit_ms)), i)
        z = min(x, len(c.ts))
        j = -1 if p.soft_stop else _scan(px, i, z, p.stop, long)
        if p.tp is not None:
            k = _scan(px, i, z if j < 0 else j, p.tp, not long)  # the stop wins a tick that reaches both
            if k >= 0:
                return k, "TP"
        if j >= 0:
            return j, "SL"
        return (x, "SIGNAL") if x < len(c.ts) else None

    def finish(self, c: Chunk) -> None:
        if self.pos is not None:
            self.a.close(c, self.pos, len(c.ts) - 1, "END_OF_TEST")
            self.pos = None


@dataclass(frozen=True)
class Day:
    """Levels known before the server day ``day``, in points."""

    day: int
    start: int  # ms of its first minute
    up: dict[int, int]  # n -> highest high of the previous n days
    dn: dict[int, int]
    n: int  # Wilder 20-day ATR of the previous day


def turtle_days(m1: SimpleNamespace, symbol: str, warmup: int = 100) -> list[Day]:
    day = sig.server_day(m1.t)
    d = sig.resample(m1, day)
    point = sig.SYMS[symbol].point
    atr = sig.atr(d, 20)
    hi = {n: sig.hi(d.h, n) for n in (10, 20, 55)}
    lo = {n: sig.lo(d.l, n) for n in (10, 20, 55)}
    return [
        Day(i, int(d.t[i]), {n: int(round(hi[n][i - 1] / point)) for n in hi},
            {n: int(round(lo[n][i - 1] / point)) for n in lo}, int(round(atr[i - 1] / point)))
        for i in range(warmup, len(d.t))
    ]  # fmt: skip


class TurtleRun:
    """Faith's Original Turtle Rules (PR #11 ``turtle_source`` with the skip rule and four units), on ticks.

    A buy / sell stop one point beyond the 20-day channel; skipped when the last 20-day breakout (taken or not) won, then the
    55-day breakout is the failsafe; a unit every N/2 up to four, all stops 2N from the newest; exit at the 10-day channel."""

    def __init__(self, account: Account, days: Sequence[Day]) -> None:
        self.a, self.days = account, days
        self.units: list[Position] = []
        self.ghost: tuple[int, int, int] | None = None  # side, entry, stop of the theoretical 20-day breakout
        self.last_won = self.skipped = False
        self.cap = 4

    def month(self, c: Chunk, start: int, end: int) -> None:
        opens = [d.start for d in self.days]
        first = max(int(np.searchsorted(opens, start, side="right")) - 1, 0)
        for k in range(first, len(self.days)):
            d = self.days[k]
            last = self.days[k + 1].start if k + 1 < len(self.days) else sig.NEVER
            if d.start >= end:
                break
            i, z = np.searchsorted(c.ts, [max(d.start, start), min(last, end)])
            self._day(c, d, int(i), int(z))

    def _open(self, c: Chunk, k: int, side: int, d: Day) -> None:
        pos = self.a.open(c, k, side, None, 2 * d.n, d.day)
        if pos is None:
            return
        self.units.append(pos)
        for u in self.units:
            u.stop = pos.stop
            self.a.guard.set_risk(u.pid, max((u.fill - u.stop) * side, 0) * u.steps * self.a.step_value)

    def _close(self, c: Chunk, k: int, why: str) -> None:
        for u in self.units:
            self.a.close(c, u, k, why)
        self.units, self.cap = [], 4

    def _day(self, c: Chunk, d: Day, i: int, z: int) -> None:
        bid, ask = c.bid, c.ask
        up = {n: v + 1 for n, v in d.up.items()}  # one point beyond the channel
        dn = {n: v - 1 for n, v in d.dn.items()}
        while i < z:
            hits = []

            def watch(px: I64, level: int, below: bool) -> None:
                j = _scan(px, i, z, level, below)
                if j >= 0:
                    hits.append(j)

            if self.ghost:
                gs, _, gstop = self.ghost
                watch(bid if gs > 0 else ask, max(gstop, dn[10]) if gs > 0 else min(gstop, up[10]), gs > 0)
            else:
                watch(ask, up[20], False)
                watch(bid, dn[20], True)
            if self.units:
                u = self.units[-1]
                watch(bid if u.side > 0 else ask, max(u.stop, dn[10]) if u.side > 0 else min(u.stop, up[10]), u.side > 0)
                if len(self.units) < self.cap:
                    watch(ask if u.side > 0 else bid, u.fill + u.side * ((d.n + 1) // 2), u.side < 0)
            elif self.skipped and self.ghost:
                watch(ask, up[55], False)
                watch(bid, dn[55], True)
            if not hits:
                return
            k = min(hits)
            b, a = int(bid[k]), int(ask[k])
            if self.units:
                u = self.units[-1]
                q = b if u.side > 0 else a
                if (q - u.stop) * u.side <= 0:
                    self._close(c, k, "SL")
                elif (q <= dn[10]) if u.side > 0 else (q >= up[10]):
                    self._close(c, k, "CHANNEL")
                elif len(self.units) < self.cap and ((a if u.side > 0 else b) - u.fill) * u.side >= (d.n + 1) // 2:
                    before = len(self.units)
                    self._open(c, k, u.side, d)
                    if len(self.units) == before:
                        self.cap = before  # refused: no further units
            if self.ghost:
                gs, ge, gstop = self.ghost
                q = b if gs > 0 else a
                if (q - gstop) * gs <= 0:
                    self.ghost, self.last_won, self.skipped = None, False, False
                elif (q <= dn[10]) if gs > 0 else (q >= up[10]):
                    self.ghost, self.last_won, self.skipped = None, (q - ge) * gs > 0, False
                elif self.skipped and not self.units and (a >= up[55] or b <= dn[55]):
                    self._open(c, k, 1 if a >= up[55] else -1, d)
                    self.skipped = False
            else:
                side = 1 if a >= up[20] else -1 if b <= dn[20] else 0
                if side:
                    fill = a if side > 0 else b
                    self.ghost = (side, fill, fill - side * 2 * d.n)
                    self.skipped = self.last_won
                    if not self.units and (not self.skipped or a >= up[55] or b <= dn[55]):
                        self._open(c, k, side, d)
                        self.skipped = False
            i = k + 1

    def finish(self, c: Chunk) -> None:
        if self.units:
            self._close(c, len(c.ts) - 1, "END_OF_TEST")


# ------------------------------------------------------------------ one instrument


def config(root: Path, symbol: str, catalog: Path, rates: Path, m_file: Path) -> f6.RunConfig:
    return f6.RunConfig(root=root, symbol=symbol, variant="time", capital=CAPITALS[0], catalog=catalog, rates=rates, m_file=m_file)


def chunk(cfg: f6.RunConfig, month: str, mult: float, raw: tuple[I64, I64, I64] | None = None) -> Chunk:
    """The month's execution quotes; 8 days of the month before are read so that the gap stress sees an opening weekend."""
    ts, bid, ask = raw if raw is not None else month_ticks(cfg, month)
    cent = cost_model.stress_ticks(bid, ask, CENT_SPREAD)
    _, blocked, b, a = f6._costs_view(cfg, ts, *cent, mult)
    k = int(np.searchsorted(ts, wf.span_ms(month, month)[0]))
    return Chunk(ts[k:], b[k:], a[k:], None if blocked is None else blocked[k:])


@lru_cache(maxsize=2)
def _load(root: Path, symbol: str, month: str) -> tuple[I64, I64, I64]:
    ts, bid, ask, _ = fd.load_ticks(root, symbol, month, month)
    return ts, bid, ask


def month_ticks(cfg: f6.RunConfig, month: str) -> tuple[I64, I64, I64]:
    months = fd.check_months(fd.FIRST_MONTH, fd.LAST_MONTH)
    k = months.index(month)
    ts, bid, ask = _load(cfg.root, cfg.symbol, month)
    if k:
        t0, b0, a0 = _load(cfg.root, cfg.symbol, months[k - 1])
        s = slice(int(np.searchsorted(t0, wf.span_ms(month, month)[0] - 8 * fd.DAY_MS)), None)
        ts, bid, ask = (np.concatenate((x[s], y)) for x, y in ((t0, ts), (b0, bid), (a0, ask)))
    return ts, bid, ask


def full_costs(cfg: f6.RunConfig, mult: float) -> cost_model.Costs:
    """The F6 acceptance cost object with the rollovers of the whole window (a position may be open for months)."""
    ts = np.array([wf.span_ms(fd.FIRST_MONTH, fd.LAST_MONTH)[0], wf.span_ms(fd.FIRST_MONTH, fd.LAST_MONTH)[1] - 1])
    px = np.array([10**6, 10**6])
    return f6._costs_view(cfg, ts, px, px + 1, mult)[0]


def prepare(cfg: f6.RunConfig, log: Callable[[str], None] = lambda s: None) -> tuple[SimpleNamespace, dict[float, tuple[I64, I64, I64]]]:
    """``(m1, minute quotes per cost multiple)``: M1 bid bars of the whole data, and the last execution quote of every minute."""
    point = sig.SYMS[cfg.symbol].point
    parts: list[tuple[np.ndarray, ...]] = []
    marks: dict[float, list[tuple[I64, I64, I64]]] = {m: [] for m in MULTS}
    months = fd.check_months(fd.FIRST_MONTH, fd.LAST_MONTH)
    for n, month in enumerate(months, 1):
        raw = month_ticks(cfg, month)
        k = int(np.searchsorted(raw[0], wf.span_ms(month, month)[0]))
        ts, bid, ask = (x[k:] for x in raw)
        minute = ts // sig.MIN_MS
        s = np.flatnonzero(np.r_[True, minute[1:] != minute[:-1]])
        e = np.r_[s[1:], len(ts)] - 1
        parts.append((minute[s] * sig.MIN_MS, bid[s] * point, np.maximum.reduceat(bid, s) * point,
                      np.minimum.reduceat(bid, s) * point, bid[e] * point, np.add.reduceat(ask - bid, s) / (e - s + 1) * point,
                      (e - s + 1).astype(float)))  # fmt: skip
        if month >= WINDOW[0]:
            for m in MULTS:
                c = chunk(cfg, month, m, raw)
                marks[m].append((c.ts[e], c.bid[e], c.ask[e]))
        log(f"{cfg.symbol} prepare {n}/{len(months)} {month}")
    cols = [np.concatenate(c) for c in zip(*parts, strict=True)]
    m1 = SimpleNamespace(**dict(zip("t o h l c spr v".split(), cols, strict=True)))
    m1.end = m1.t + sig.MIN_MS
    return m1, {m: tuple(np.concatenate(c) for c in zip(*v, strict=True)) for m, v in marks.items()}


def build(symbol: str, m1: SimpleNamespace, cfg: f6.RunConfig, marks: dict[float, tuple[I64, I64, I64]]) -> dict[Any, Any]:
    """Every account of one instrument: ``(trial, capital, cost multiple) -> run``."""
    in_gap = f6.effective(cfg)[2]
    runs: dict[Any, Any] = {}
    plans = {t: sig.plans(n, symbol, m1, CENT_SPREAD) for t, (n, s) in sig.TRIALS.items() if s == symbol and n != "turtle20"}
    days = turtle_days(m1, symbol)
    for m in MULTS:
        costs = full_costs(cfg, m)
        for cap in CAPITALS:
            for t, (name, s) in sig.TRIALS.items():
                if s != symbol:
                    continue
                a = Account(symbol, cap, costs, marks[m], in_gap)
                runs[t, cap, m] = TurtleRun(a, days) if name == "turtle20" else PlanRun(a, plans[t])
    return runs


def run_symbol(cfg: f6.RunConfig, window: tuple[str, str] = WINDOW,
           log: Callable[[str], None] = lambda s: None) -> dict[Any, wf.TrialRun]:  # fmt: skip
    m1, marks = prepare(cfg, log)
    runs = build(cfg.symbol, m1, cfg, marks)
    months = fd.check_months(*window)
    for n, month in enumerate(months, 1):
        raw = month_ticks(cfg, month)
        start, end = wf.span_ms(month, month)
        for m in MULTS:
            c = chunk(cfg, month, m, raw)
            for key, r in runs.items():
                if key[2] == m:
                    r.month(c, start, end)
                    if month == window[1]:
                        r.finish(c)
        log(f"{cfg.symbol} replay {n}/{len(months)} {month}")
    return {key: r.a.result() for key, r in runs.items()}


def evaluate(by_mult: dict[float, wf.TrialRun], capital: float, window: tuple[str, str] = WINDOW) -> wf.WalkForwardResult:
    """The walk-forward view of one trial and deposit from its finished runs; the DSR is added by ``f6_runner.finalize``."""
    return wf.evaluate_blocks(
        lambda c: (lambda first, last: by_mult[c]),
        [wf.Block("..".join(window), *window)],
        start_balance=capital,
        n_trials=N_TRIALS,
        n_sharpes=N_SHARPES,
        allowed=ALLOWED,
        day_of=ny17_day,
    )
