"""F10 gold macro, Standard Cent model: weekly plans, tick replay and the four trials (prereg-v4 F10 spec, section 3). RESEARCH TOOL.

The rule is OURS: the source (Chicago Fed Letter 464) has no trading rule. Every week: the sign of the change of the 10-year TIPS yield
between the last values of the two previous ISO weeks decides the side (yield down = long gold); entry on the first tick from Monday
03:00 New York, exit on the first tick from Friday 16:00 New York or at the stop, ``k`` x ATR(20 days) from the fill. No target.

Only data known at the entry is used: a yield value is published by about 18:00 New York on its own day, the latest one used is
Friday's; ATR and the dollar change use completed server days (17:00 to 17:00 New York) only.

Reused unchanged: ``f6_data`` (ticks), the F6 acceptance costs (S2 + W1 + G90), ``F6Gate`` / ``RiskGuard``, ``walk_forward``.
Quotes are the Pro ticks with every spread widened x1.6 (``EXNESS_CENT_MODEL.md``); one Cent lot of gold = 1 ounce.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f6_data as fd
from vektorix.backtest import f6_replay as rp
from vektorix.backtest import f6_runner as f6
from vektorix.backtest import f10_signals as sig
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.f1_reference import Spec
from vektorix.backtest.f2_reference import _first_beyond
from vektorix.backtest.mt5_ticks import ny_close_server_ms_np
from vektorix.backtest.risk_guard import F6Gate, RiskGuard, RiskLimits, ny17_day

I64 = NDArray[np.int64]
Quotes = tuple[I64, I64, I64]
NY = ZoneInfo("America/New_York")
EPOCH = date(1970, 1, 1)
SYMBOL = "XAUUSD"
CENT_SPREAD = 1.6
ATR_DAYS = 20
BEFORE_MS = 8 * fd.DAY_MS
ENTRY_WAIT_MS = fd.DAY_MS  # no tick within 24 h of Monday 03:00: the week is skipped
WINDOW = ("2019-04", "2026-10")  # the decision window of the other v4 families
ALLOWED = ("2017-01", "2026-10")
SPEC = Spec(digits=3, contract_size=1.0, s_med=163, risk=0.01)  # contract: 1 Cent lot = 1 ounce
# trial id -> (only weeks in which the dollar moved with the yield, stop in ATR)
TRIALS: dict[str, tuple[bool, float]] = {
    "F10-XAUUSD-all-s1": (False, 1.0),
    "F10-XAUUSD-all-s2": (False, 2.0),
    "F10-XAUUSD-usd-s1": (True, 1.0),
    "F10-XAUUSD-usd-s2": (True, 2.0),
}


@dataclass(frozen=True)
class Plan:
    day: int  # server day (days since 1970) of the entry Monday
    entry_ms: int
    exit_ms: int
    side: int
    usd_agrees: bool
    atr: float  # points


def ny_ms(day: date, hour: int) -> int:
    return int(datetime(day.year, day.month, day.day, hour, tzinfo=NY).timestamp() * 1000)


@lru_cache(maxsize=8)
def daily_bars(root: Path, symbol: str, first: str, last: str) -> pd.DataFrame:
    """Server-day bid bars (points), index = day number; the early Sunday open belongs to Monday."""
    parts = []
    for m in fd.check_months(first, last):
        ts, bid, _, _ = fd.load_ticks(root, symbol, m, m)
        day = ny_close_server_ms_np(ts) // fd.DAY_MS
        day = np.where((day + 3) % 7 == 6, day + 1, day)
        g = pd.DataFrame({"day": day, "bid": bid}).groupby("day")["bid"]
        parts.append(g.agg(high="max", low="min", close="last"))
    return pd.concat(parts).groupby(level=0).agg({"high": "max", "low": "min", "close": "last"})


def plans(yields: dict[date, float], gold: pd.DataFrame, dollar: Sequence[pd.DataFrame]) -> list[Plan]:
    """One plan per week with a changed yield. ``gold`` and ``dollar`` (EURUSD, GBPUSD): ``daily_bars``."""
    days = gold.index.to_numpy(dtype=np.int64)
    high, low, close = (gold[c].to_numpy(dtype=float) for c in ("high", "low", "close"))
    atr = sig.atr(high, low, close, ATR_DAYS)
    out: list[Plan] = []
    monday = min(yields) + timedelta(days=7 - min(yields).weekday())
    while monday <= max(yields) + timedelta(days=7):
        this, before = (
            max((d for d in (monday - timedelta(days=n) for n in range(a, a + 7)) if d in yields), default=None)
            for a in (1, 8)
        )
        day = (monday - EPOCH).days
        i = int(np.searchsorted(days, day))  # bars before ``i`` are completed at the entry
        monday += timedelta(days=7)
        if this is None or before is None or i >= len(days) or math.isnan(atr[i]):
            continue
        change = round(yields[this] - yields[before], 4)
        if change == 0:
            continue
        ends = [(d - EPOCH).days for d in (before, this)]
        moves = []
        for b in dollar:
            a, z = (b["close"].loc[:e] for e in ends)
            if len(a) and len(z):
                moves.append(math.log(z.iloc[-1] / a.iloc[-1]))
        up = -math.fsum(moves)  # EURUSD and GBPUSD down = dollar up
        m = monday - timedelta(days=7)
        out.append(
            Plan(day, ny_ms(m, 3), ny_ms(m + timedelta(days=4), 16), -1 if change > 0 else 1,
                 len(moves) == len(dollar) and change * up > 0, float(atr[i]))
        )  # fmt: skip
    return out


class Replayer:
    """One gold leg. Carries the attributes ``F6Gate`` reads (``symbol``, ``ts``, ``bid``, ``ask``, ``step_value``, ``log``)."""

    def __init__(self, stop_atr: float, spec: Spec, account: rp.Account, gate: F6Gate) -> None:
        self.symbol, self.stop_atr, self.spec, self.account, self.gate = SYMBOL, stop_atr, spec, account, gate
        self.step_value = spec.contract_size * spec.lot_step / 10**spec.digits
        self.log = rp.Log()

    def load(self, quotes: Quotes, costs: cost_model.Costs, end_ms: int,
             in_gap: Callable[[int, int], bool] | None = None) -> None:  # fmt: skip
        self.ts, self.bid, self.ask = quotes
        self.costs, self.end_ms, self.in_gap = costs, end_ms, in_gap
        self.gate.attach([self])

    def step(self, p: Plan) -> None:
        ts, bid, ask, spec = self.ts, self.bid, self.ask, self.spec
        e = int(np.searchsorted(ts, p.entry_ms))
        t = int(ts[e]) if e < len(ts) else -1
        if e >= len(ts) - 1 or t >= min(p.entry_ms + ENTRY_WAIT_MS, self.end_ms):
            self.log.skips.append((p.day, t, "NO_MARKET"))
            return
        if self.in_gap is not None and self.in_gap(p.entry_ms - spec.late_ms, t):
            self.log.skips.append((p.day, t, "SKIPPED_BLOCKED:gap"))
            return
        long = p.side > 0
        fill = int(ask[e] if long else bid[e])
        dist = max(math.ceil(self.stop_atr * p.atr), 1)
        stop = fill - p.side * dist
        if (bid[e] <= stop) if long else (ask[e] >= stop):
            self.log.skips.append((p.day, t, "SKIPPED_BEYOND_LEVEL"))
            return
        balance = self.account.balance_at(t)
        scale = self.gate.risk_scale(t, SYMBOL)
        steps = math.floor(spec.risk * scale * balance / (dist * self.step_value) + 1e-9)
        low, high = round(spec.lot_min / spec.lot_step), round(spec.lot_max / spec.lot_step)
        forced, steps = steps < low, min(max(steps, low), high)
        planned = dist * steps * self.step_value
        margin = steps * self.step_value * fill / spec.leverage
        # 3 % per trade, open risk, daily loss, drawdown, and margin covered at the stop (``margin_covers_stop``)
        why = self.gate.allow(t, planned, "L" if long else "S", SYMBOL, self.account, margin)
        if why:
            self.log.skips.append((p.day, t, why))
            return
        px, last = bid if long else ask, len(ts) - 1
        x, end = int(np.searchsorted(ts, p.exit_ms)), int(np.searchsorted(ts, self.end_ms))
        due = min(x, end, last)
        j = _first_beyond(px, e + 1, due, stop, below=long)
        if j >= 0:
            reason = "SL"
        else:
            j = due
            reason = "TIME_EXIT" if x == due else "END_OF_FOLD" if end == due else "END_OF_TEST"
        c, spread = self.costs, int(ask[e] - bid[e])
        t_x, out = int(ts[j]), int(px[j])
        entry_booked = c.exec_price(fill, long, spread)
        exit_booked = c.exec_price(out, not long, int(ask[j] - bid[j]))
        # W1 would PAY a gold short while the dollar rate is above ``m``; the broker's table never pays (short 0), so income is refused
        swap = min(c.swap_for(p.side, t, t_x, steps, self.step_value, fill)[1], 0.0)
        commission = c.commission_usd(steps, spec.lot_step)
        gross = p.side * (out - fill) * steps * self.step_value
        net = p.side * (exit_booked - entry_booked) * steps * self.step_value + swap - commission
        self.account.add(t, t_x, net, planned, SYMBOL)
        self.log.trades.append(
            rp.Trade(p.day, e, j, t, t_x, p.side, fill, out, entry_booked, exit_booked, stop, dist, steps, forced, reason,
                     swap, commission, gross, net, planned, spread)
        )  # fmt: skip


@lru_cache(maxsize=4)
def _month(root: Path, month: str) -> Quotes:
    """One month of Cent quotes: the Pro ticks with the spread widened."""
    ts, bid, ask, _ = fd.load_ticks(root, SYMBOL, month, month)
    return ts, *cost_model.stress_ticks(bid, ask, CENT_SPREAD)


def _around(root: Path, month: str) -> Quotes:
    """The month with 8 days before (a position carried in is valued from its first minute) and 10 days after (the longest hold)."""
    all_months = fd.check_months(fd.FIRST_MONTH, fd.LAST_MONTH)
    k = all_months.index(month)
    a, b = wf.span_ms(month, month)
    parts = []
    for m in all_months[max(k - 1, 0) : k + 2]:
        if (root / SYMBOL / f"{m}.parquet").exists():
            ts, bid, ask = _month(root, m)
            s = slice(*np.searchsorted(ts, [a - BEFORE_MS, b + 10 * fd.DAY_MS]))
            parts.append((ts[s], bid[s], ask[s]))
    ts, bid, ask = (np.concatenate(c) for c in zip(*parts, strict=True))
    return ts, bid, ask


def make_trial(cfg: f6.RunConfig, weeks: Sequence[Plan], stop_atr: float, cost_mult: float = 1.0) -> wf.TrialFn:
    """``trial_fn(first, last)``: one account and one ``RiskGuard`` over the whole period, ticks read month by month.

    ``cfg``: capital, view, risk and the cost inputs (its F6 ``variant`` is not used). ``weeks``: the plans of the trial."""
    limits = RiskLimits(flag_only=frozenset({"TRADE_RISK", "OPEN_RISK"})) if cfg.view == "a" else RiskLimits()
    spec = Spec(**{**SPEC.__dict__, "risk": cfg.risk, "start_balance": cfg.capital})
    in_gap = f6.effective(cfg)[2]

    def trial_fn(first: str, last: str) -> wf.TrialRun:
        start, end = wf.span_ms(first, last)
        guard = RiskGuard(cfg.capital, limits, day_of=ny17_day)
        gate = F6Gate(guard)
        rep = Replayer(stop_atr, spec, rp.Account(cfg.capital), gate)
        todo = [p for p in weeks if start <= p.entry_ms < end]
        ts: I64 = np.empty(0, np.int64)
        for month in fd.check_months(first, last):
            a, b = wf.span_ms(month, month)
            raw = _around(cfg.root, month)
            costs, _, bid, ask = f6._costs_view(cfg, *raw, cost_mult)
            ts = raw[0]
            if month != first:
                gate.risk_scale(a, SYMBOL)  # marks of the past month on ITS quotes, before the new ones are attached
            rep.load((ts, bid, ask), costs, end, in_gap)
            for p in todo:
                if a <= p.entry_ms < b:
                    rep.step(p)
        gate.finish()
        return wf.TrialRun.from_guard(rep.log.trades, guard, quotes_ms=(ts,))

    return trial_fn


def evaluate(cfg: f6.RunConfig, weeks: Sequence[Plan], trial: str, window: tuple[str, str] = WINDOW,
             allowed: tuple[str, str] = ALLOWED) -> wf.WalkForwardResult:  # fmt: skip
    """The decision run of one trial on one capital and view; the DSR is filled in by ``f6_runner.finalize``."""
    usd_only, stop_atr = TRIALS[trial]
    mine = [p for p in weeks if p.usd_agrees or not usd_only]
    return wf.evaluate_blocks(
        lambda c: make_trial(cfg, mine, stop_atr, c),
        [wf.Block("..".join(window), *window)],
        start_balance=cfg.capital,
        n_trials=f6.N_TRIALS,
        n_sharpes=len(TRIALS),
        allowed=allowed,
        day_of=ny17_day,
    )


def load_plans(root: Path, macro: Path, first: str = fd.FIRST_MONTH, last: str = fd.LAST_MONTH) -> list[Plan]:
    a, b = date.fromisoformat(f"{first}-01"), date.fromisoformat(f"{last}-28") + timedelta(days=4)
    y = sig.read_real_yield(macro / "treasury_real", a, b)
    gold, eur, gbp = (daily_bars(root, s, first, last) for s in (SYMBOL, "EURUSD", "GBPUSD"))
    return plans(y, gold, (eur, gbp))


def replay_counts(weeks: Sequence[Plan], capital: float, trial: str) -> dict[str, Any]:
    """Entries whose loss at the stop fits 3 % of ``capital`` at the minimum lot: a count from ATR only, no result is read."""
    usd_only, k = TRIALS[trial]
    a, b = wf.span_ms(*WINDOW)
    loss = np.array([k * p.atr for p in weeks if a <= p.entry_ms < b and (p.usd_agrees or not usd_only)])
    loss = loss * SPEC.contract_size * SPEC.lot_min / 10**SPEC.digits
    return {"signals": len(loss), "fits_3pct": int((loss <= 0.03 * capital).sum()), "fits_1pct": int((loss <= 0.01 * capital).sum())}
