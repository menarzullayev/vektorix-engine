"""GM family: 6 gold M1 trials in the Standard Cent model (prereg-v4 GM spec). RESEARCH TOOL.

Signals are three fixed rules on completed M1 bid bars; execution, costs, risk guard and walk-forward view are the ones of
the TG family (``tg_runner``), unchanged. Only the window of the minute marks differs, hence the own ``prepare``.
"""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import numpy as np

from vektorix.backtest import f6_data as fd
from vektorix.backtest import f6_runner as f6
from vektorix.backtest import tg_runner as tg
from vektorix.backtest import tg_signals as sig
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.risk_guard import ny17_day

SYMBOL = "XAUUSD"
WINDOW = ("2016-10", "2026-10")  # decision window: the whole allowed history
RECENT = ("2024-10", "2026-10")  # separate accounts, report only
CAPITALS = tg.CAPITALS
MULTS = tg.MULTS
STOP_ATR = 5.0
COST_RISK = 0.10
# acceptance cost of one round trip in Pro spreads: Cent 1.6 x stress 1.5 x (1 spread + 1.5 slippage a side)
HEAVY = tg.CENT_SPREAD * 1.5 * (1 + 2 * 1.5)
LAST_ENTRY_MIN = EXIT_MIN = 20 * 60 + 45  # UTC: flat before the 21:00 daily break and the Friday close
WARMUP = 200
RULES = ("momentum", "bollinger", "ema")
TARGETS = (1.0, 2.0)
TRIALS: dict[str, tuple[str, float]] = {f"GM-{n}-{r:g}R": (n, r) for n in RULES for r in TARGETS}
N_TRIALS, N_SHARPES = 192, len(TRIALS)
DAY_MS = 86_400_000


def sides(name: str, b: SimpleNamespace) -> np.ndarray:
    """+1 / -1 / 0 per bar, from that bar and earlier ones."""
    if name == "momentum":  # follow the first close outside the previous 20 bars
        top = np.r_[np.nan, sig.hi(b.h, 20)[:-1]]
        bot = np.r_[np.nan, sig.lo(b.l, 20)[:-1]]
        up, down = b.c > top, b.c < bot
        direction = 1
    elif name == "bollinger":  # fade the first close outside Bollinger(20, 2)
        mid = sig.sma(b.c, 20)
        sd = np.sqrt(np.maximum(sig.sma(b.c**2, 20) - mid**2, 0))
        up, down = b.c > mid + 2 * sd, b.c < mid - 2 * sd
        direction = -1
    elif name == "ema":  # follow the EMA 9 / 21 cross
        above = sig.ema(b.c, 9) > sig.ema(b.c, 21)
        up, down, direction = above, ~above, 1
    else:
        raise ValueError(name)
    first_up = up & ~np.r_[up[:1], up[:-1]]
    first_down = down & ~np.r_[down[:1], down[:-1]]
    return direction * (first_up.astype(np.int8) - first_down.astype(np.int8))


def plans(name: str, target_r: float, m1: SimpleNamespace) -> list[sig.Plan]:
    """``m1.spr`` is the mean Pro spread of the signal minute, known when the plan is made."""
    point = sig.SYMS[SYMBOL].point
    atr = sig.atr(m1, 14)
    side = sides(name, m1)
    day = m1.end // DAY_MS
    of_day = (m1.end % DAY_MS) // sig.MIN_MS
    weekday = (day + 3) % 7 < 5
    ok = (side != 0) & weekday & (of_day < LAST_ENTRY_MIN) & (atr > 0) & (HEAVY * m1.spr <= COST_RISK * STOP_ATR * atr)
    ok[:WARMUP] = False
    return [
        sig.Plan(int(m1.end[i]), int(side[i]), stop_dist=float(STOP_ATR * atr[i] / point), tp_r=target_r,
                 exit_ms=int(day[i]) * DAY_MS + EXIT_MIN * sig.MIN_MS)
        for i in np.flatnonzero(ok).tolist()
    ]  # fmt: skip


def prepare(cfg: f6.RunConfig, log: Callable[[str], None] = lambda s: None) -> tuple[SimpleNamespace, dict[float, tuple[Any, ...]]]:
    """``tg_runner.prepare`` with the minute marks of ``WINDOW``: M1 bid bars and the last execution quote of every minute."""
    point = sig.SYMS[cfg.symbol].point
    parts: list[tuple[np.ndarray, ...]] = []
    marks: dict[float, list[tuple[np.ndarray, ...]]] = {m: [] for m in MULTS}
    months = fd.check_months(fd.FIRST_MONTH, fd.LAST_MONTH)
    for n, month in enumerate(months, 1):
        raw = tg.month_ticks(cfg, month)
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
                c = tg.chunk(cfg, month, m, raw)
                marks[m].append((c.ts[e], c.bid[e], c.ask[e]))
        log(f"prepare {n}/{len(months)} {month}")
    cols = [np.concatenate(c) for c in zip(*parts, strict=True)]
    m1 = SimpleNamespace(**dict(zip(["t", "o", "h", "l", "c", "spr", "v"], cols, strict=True)))
    m1.end = m1.t + sig.MIN_MS
    return m1, {m: tuple(np.concatenate(c) for c in zip(*v, strict=True)) for m, v in marks.items()}


def run_all(cfg: f6.RunConfig, log: Callable[[str], None] = lambda s: None) -> dict[tuple[str, float, float, str], wf.TrialRun]:
    """``(trial, capital, cost multiple, "full" | "recent") -> run``; the recent accounts run at x1.0 only."""
    m1, marks = prepare(cfg, log)
    in_gap = f6.effective(cfg)[2]
    made = {t: plans(n, r, m1) for t, (n, r) in TRIALS.items()}
    costs = {m: tg.full_costs(cfg, m) for m in MULTS}
    runs: dict[tuple[str, float, float, str], tuple[str, tg.PlanRun]] = {}
    for t in TRIALS:
        for cap in CAPITALS:
            for view, window, mults in (("full", WINDOW, MULTS), ("recent", RECENT, (1.0,))):
                for m in mults:
                    account = tg.Account(cfg.symbol, cap, costs[m], marks[m], in_gap)
                    runs[t, cap, m, view] = (window[0], tg.PlanRun(account, made[t]))
    months = fd.check_months(*WINDOW)
    for n, month in enumerate(months, 1):
        raw = tg.month_ticks(cfg, month)
        start, end = wf.span_ms(month, month)
        for m in MULTS:
            c = tg.chunk(cfg, month, m, raw)
            for key, (first, r) in runs.items():
                if key[2] == m and month >= first:
                    r.month(c, start, end)
                    if month == WINDOW[1]:
                        r.finish(c)
        log(f"replay {n}/{len(months)} {month}")
    return {key: r.a.result() for key, (_, r) in runs.items()}


def evaluate(by_mult: dict[float, wf.TrialRun], capital: float) -> wf.WalkForwardResult:
    return wf.evaluate_blocks(
        lambda c: (lambda first, last: by_mult[c]),
        [wf.Block("..".join(WINDOW), *WINDOW)],
        start_balance=capital,
        n_trials=N_TRIALS,
        n_sharpes=N_SHARPES,
        allowed=WINDOW,
        day_of=ny17_day,
    )
