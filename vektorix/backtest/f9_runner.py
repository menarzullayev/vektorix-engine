"""F9 trial runner: one instrument, one continuous account per deposit, Exness Standard Cent research model.

``event_ticks`` (raw quotes around the releases, through ``f6_data.load_ticks`` / ``clean_ticks``) -> ``f9_events.signals`` ->
``Replayer`` (fills, stop, time exit) -> ``RiskGuard`` / ``F6Gate`` -> ``walk_forward``. Nothing is fitted or selected.

The signal reads the source quotes; the account pays more: spread x2 (Cent) x1.5 (acceptance view S2) x ``cost_mult``, plus
slippage on both executions that grows with the spread of that tick, so a release that widens the spread costs more. The margin
rule is the strict one of audit F-4 (``margin_covers_stop``): at the stop the equity must still exceed the margin.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f6_data as fd
from vektorix.backtest import f6_replay as rp
from vektorix.backtest import f9_events as f9
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.f2_reference import S_MED_FROZEN, _first_beyond
from vektorix.backtest.f6_sizing import SymbolSpec
from vektorix.backtest.risk_guard import F6Gate, RiskGuard, RiskLimits, ny17_day

TRIALS = {"F9-EURUSD-T5": "EURUSD", "F9-GBPUSD-T5": "GBPUSD", "F9-XAUUSD-T5": "XAUUSD"}
TIERS, T_MIN, K = (1,), 5, 1.0
N_TRIALS, N_SHARPES = 141, 3
RISK = 0.01
WINDOW = (fd.FIRST_MONTH, fd.LAST_MONTH)
# Standard Cent, ASSUMPTION until the terminal confirms it: a lot 100 times smaller, no commission, twice the Pro spread
CENT_LOT, CENT_SPREAD = 0.01, 2.0
SPECS = {
    "EURUSD": SymbolSpec(5, 100_000 * CENT_LOT),
    "GBPUSD": SymbolSpec(5, 100_000 * CENT_LOT),
    "XAUUSD": SymbolSpec(3, 100 * CENT_LOT),
}
Quotes = tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64]]
SIGNAL_FROM_MS, SIGNAL_TO_MS = 10 * f9.MIN, 6 * f9.MIN  # quotes handed to the signal, around T0


@dataclass(frozen=True)
class RunConfig:
    root: Path
    events: Path
    symbol: str
    capital: float
    view: str = "b"
    window: tuple[str, str] = WINDOW

    def __post_init__(self) -> None:
        if self.symbol not in SPECS or self.view not in ("a", "b"):
            raise ValueError(f"bad run config {self.symbol} view {self.view}")


def event_ticks(
    root: Path, symbol: str, plans: Sequence[f9.Plan], window: tuple[str, str]
) -> Quotes:
    """Quotes from 10 min before each release to the first quote at or after its latest exit, all releases in one time-ordered
    array. The exit quote may lie in a later month (market closed); at the end of the window it may be missing."""
    months = fd.check_months(*window)
    parts: list[Quotes] = []
    open_from: list[tuple[int, int]] = []  # (from, exit_by) whose exit quote has not been seen yet
    todo = sorted((p.t0 - SIGNAL_FROM_MS, p.exit_by) for p in plans)
    for m in months:
        start, end = wf.span_ms(m, m)
        now = open_from + [w for w in todo if start <= w[0] < end]
        open_from = []
        if not now:
            continue
        if fd.digits_of(root, symbol, m) != SPECS[symbol].digits:
            raise ValueError(f"{symbol} {m}: unexpected price decimals")
        ts, bid, ask, _ = fd.load_ticks(root, symbol, m, m)
        keep = np.zeros(len(ts), dtype=bool)
        for lo, hi in now:
            z = int(np.searchsorted(ts, hi, side="left"))
            keep[int(np.searchsorted(ts, lo, side="left")) : z + 1] = True
            if z == len(ts):
                open_from.append((lo, hi))
        parts.append((ts[keep], bid[keep], ask[keep]))
    if not parts:
        raise ValueError(f"{symbol}: no release inside {window}")
    return tuple(np.concatenate(c) for c in zip(*parts, strict=True))  # type: ignore[return-value]


@lru_cache(maxsize=4)
def prepared(
    root: Path, events: Path, symbol: str, window: tuple[str, str]
) -> tuple[Quotes, tuple[f9.Signal, ...]]:
    """Raw quotes and the signals of one trial (the same for every deposit, view and cost multiple)."""
    start, end = wf.span_ms(*window)
    plans = [p for p in f9.plans(f9.load_events(events), symbol, TIERS) if start <= p.t0 < end]
    ts, bid, ask = event_ticks(root, symbol, plans, window)
    near = {}
    for p in plans:
        a, b = np.searchsorted(ts, [p.t0 - SIGNAL_FROM_MS, p.t0 + SIGNAL_TO_MS])
        near[p.t0] = (ts[a:b], bid[a:b], ask[a:b])
    sig = f9.signals(plans, near, symbol, T_MIN, K, S_MED_FROZEN[symbol], CENT_SPREAD)
    return (ts, bid, ask), tuple(sig)


def scenario(symbol: str, cost_mult: float = 1.0) -> cost_model.Scenario:
    """S2 on the Cent spread. FX slippage per execution: 1 pip + half of the widened spread; gold: 1.5 x the widened spread.
    Every exit comes before the 17:00 New York rollover; should a closed market delay one, it pays twice the nominal swap."""
    gold = symbol == "XAUUSD"
    s = cost_model.scenario("SS06A", "SWAP2X", symbol, gold_heavy_slippage=gold)
    return replace(
        s,
        name=f"S2-CENT-x{cost_mult}",
        spread_mult=s.spread_mult * CENT_SPREAD * cost_mult,
        slip_points=round(s.slip_points * cost_mult),
        slip_spread_mult=(s.slip_spread_mult if gold else 0.5) * cost_mult,
    )


class Replayer:
    """Executes signals on the widened quotes. Same conventions as ``f6_replay``: market order on the signal's entry tick, stop
    on touch of the exit-side quote and filled at THAT tick, never at the stop level; money in ``log`` as ``f6_replay.Trade``."""

    def __init__(
        self,
        symbol: str,
        quotes: Quotes,
        costs: cost_model.Costs,
        account: rp.Account,
        gate: F6Gate,
    ) -> None:
        self.symbol, self.costs, self.account, self.gate = symbol, costs, account, gate
        self.ts = quotes[0]
        self.bid, self.ask = cost_model.stress_ticks(
            quotes[1], quotes[2], costs.scenario.spread_mult
        )
        self.spec = SPECS[symbol]
        self.step_value = self.spec.usd_per_point_lot * self.spec.lot_step
        self.min_steps = round(self.spec.lot_min / self.spec.lot_step)
        self.max_steps = round(self.spec.lot_max / self.spec.lot_step)
        self.busy_until = -1
        self.log = rp.Log()

    def step(self, i: int, sig: f9.Signal) -> None:
        reason = self._enter(i, sig)
        if reason:
            self.log.skips.append((i, sig.entry_ms, reason))

    def _enter(self, i: int, sig: f9.Signal) -> str:
        ts, last, long = self.ts, len(self.ts) - 1, sig.side > 0
        e = int(np.searchsorted(ts, sig.entry_ms, side="left"))
        if e >= last:
            return "LAST_TICK"
        if sig.entry_ms <= self.busy_until:
            return "SKIPPED_OPEN_POSITION"
        eb, ea = int(self.bid[e]), int(self.ask[e])
        fill, stop = (ea if long else eb), sig.stop
        if (eb <= stop) if long else (ea >= stop):
            return "SKIPPED_BEYOND_LEVEL"
        dist = abs(fill - stop)
        balance = self.account.balance_at(sig.entry_ms)
        risk = RISK * self.gate.risk_scale(sig.entry_ms, self.symbol)
        want = min(math.floor(risk * balance / (dist * self.step_value) + 1e-9), self.max_steps)
        steps = max(want, self.min_steps)
        planned = dist * steps * self.step_value
        price = fill * 10.0**-self.spec.digits
        margin = steps * self.spec.lot_step * self.spec.contract_size * price / self.spec.leverage
        if margin >= balance - planned:  # margin_covers_stop
            return "SKIPPED_MARGIN"
        refused = self.gate.allow(
            sig.entry_ms, planned, "L" if long else "S", self.symbol, self.account, margin
        )
        if refused:
            return refused
        px = self.bid if long else self.ask
        x = int(np.searchsorted(ts, sig.plan.exit_by, side="left"))
        j = _first_beyond(px, e + 1, min(x, last), stop, below=long)
        why = "SL"
        if j < 0:
            j, why = (x, "TIME_EXIT") if x <= last else (last, "END_OF_TEST")
        out = int(px[j])
        entry_booked = self.costs.exec_price(fill, long, ea - eb)
        exit_booked = self.costs.exec_price(out, not long, int(self.ask[j]) - int(self.bid[j]))
        t_x = int(ts[j])
        _, swap = self.costs.swap_for(sig.side, sig.entry_ms, t_x, steps, self.step_value, fill)
        value = sig.side * steps * self.step_value
        net = (exit_booked - entry_booked) * value + swap
        self.busy_until = t_x
        self.account.add(sig.entry_ms, t_x, net, planned, self.symbol)
        self.log.trades.append(
            rp.Trade(
                i, e, j, sig.entry_ms, t_x, sig.side, fill, out, entry_booked, exit_booked, stop, dist, steps,
                want < self.min_steps, why, swap, 0.0, (out - fill) * value, net, planned, ea - eb,
            )
        )  # fmt: skip
        return ""


def make_trial(cfg: RunConfig, cost_mult: float = 1.0) -> wf.TrialFn:
    """``trial_fn(first, last)``: one account and one guard from the first to the last release of the period."""
    flags = frozenset({"TRADE_RISK", "OPEN_RISK"}) if cfg.view == "a" else frozenset[str]()

    def trial_fn(first: str, last: str) -> wf.TrialRun:
        start, end = wf.span_ms(first, last)
        quotes, sig = prepared(cfg.root, cfg.events, cfg.symbol, cfg.window)
        ts = quotes[0]
        costs = cost_model.Costs(
            scenario(cfg.symbol, cost_mult), *cost_model.rollovers(int(ts[0]), int(ts[-1]))
        )
        guard = RiskGuard(cfg.capital, RiskLimits(flag_only=flags), day_of=ny17_day)
        gate = F6Gate(guard)
        rep = Replayer(cfg.symbol, quotes, costs, rp.Account(cfg.capital), gate)
        gate.attach([rep])
        for i, s in enumerate(sig):
            if s.status == "ENTRY" and start <= s.entry_ms < end:
                rep.step(i, s)
        gate.finish()
        return wf.TrialRun.from_guard(rep.log.trades, guard, quotes_ms=(ts,))

    return trial_fn


def evaluate(cfg: RunConfig) -> wf.WalkForwardResult:
    """The decision run at cost x1, x1.25 and x1.5; the DSR is added once the three trials are known (``f6_runner.finalize``)."""
    block = wf.Block(f"{cfg.window[0]}..{cfg.window[1]}", *cfg.window)
    return wf.evaluate_blocks(
        lambda c: make_trial(cfg, c),
        [block],
        start_balance=cfg.capital,
        n_trials=N_TRIALS,
        n_sharpes=N_SHARPES,
        allowed=WINDOW,
        day_of=ny17_day,
    )


def signal_counts(cfg: RunConfig) -> dict[str, Any]:
    """How many releases ended in which status (no result)."""
    _, sig = prepared(cfg.root, cfg.events, cfg.symbol, cfg.window)
    out: dict[str, Any] = {}
    for s in sig:
        out[s.status] = out.get(s.status, 0) + 1
    return out
