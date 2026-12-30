"""Walk-forward runner shared by the research engines: rolling folds with training-only selection, or fixed date blocks.

The runner knows no engine. The caller supplies ``trial_fn(first, last) -> trades`` that replays ONE parameter set on ONE
period (months ``YYYY-MM`` or days ``YYYY-MM-DD``, both ends included, UTC) from the same starting balance every time; warm-up
data before ``first`` are the trial's own business, entries before ``first`` are not allowed. A trade is a mapping, an object
with attributes, or a tuple in ``TRADE_COLUMNS`` order; needed are ``entry_ms``, ``exit_ms``, ``net_usd`` and
``exit_reason`` (``initial_risk_usd`` for the R selector). For drawdowns with the floating result return
``TrialRun(trades, daily_equity)``; with a bare list the equity is realised only and ``equity_basis`` says so. A run under a
``RiskGuard`` is returned as ``TrialRun.from_guard(trades, guard, quotes_ms)``: only that carries the 20 % stop and the
drawdown inside the day, and the demo gate does not pass without it.

Rules:

* Selection uses the training trades at cost x1.0 only. The chosen parameter is then replayed on the test period at every cost
  multiple; the test period of a parameter that was not chosen is never opened. The choice is not repeated per cost multiple.
* A period outside ``allowed`` raises ``PermissionError`` before the trial runs.
* A position open at the end of a period must be closed by the trial at that moment's bid / ask with costs, reason
  ``END_OF_FOLD`` (its first tick at or after the end is accepted). With ``quotes_ms`` a stop, target or time exit that falls
  on exactly that first tick (a gap over the boundary) is the same event and gets the same label. ``END_OF_TEST``, the engines' label for "the data of
  this period ended", is renamed to it. Any other trade reaching outside its period is an error, not a filter.
* Every period starts from ``start_balance`` again, so the out-of-sample series is chained from the daily RETURNS of the
  periods; drawdown and DSR come from that chain, ``net_usd`` and the profit factor from the USD results of the trades.
* Costs x1.25 / x1.5 need a new replay (the spread sits inside the fill prices), hence ``make_trial(..., cost_mult)``.
* DSR: ``n_trials`` is the number of ALL trials behind the hypothesis (141 for the 2026-12-30 wave) and has no default.
  ``trial_sharpes`` are the per-day Sharpe ratios of EVERY registered trial of the hypothesis (F6: 6, crypto: 9), not only of
  the variants compared here; ``n_sharpes`` is their number in the frozen specification and has no default either. With fewer,
  or with a value that is not finite, there is no DSR and the gate fails. ``train_sharpes`` of each run feeds the list; add them afterwards with ``with_dsr`` (no replay needed).
* The standard deviation of the trial Sharpes is at least 1/sqrt(T), T = days of the judged series: the estimation noise of a
  daily Sharpe. Look-alike variants would otherwise make the expected maximum, and with it the deflation, vanish.
* A halt (20 % drawdown) in any test period, at cost x1.0 or x1.25, fails the gate, whatever the later periods earned.
  ``max_dd`` runs over the chained equity of all periods, with the highs and lows a guard saw inside the day.

Gate on ONE continuous account (the demo decision since 2026-12-30): pass a single ``Block`` that spans the whole
out-of-sample range to ``evaluate_blocks``, so that the balance, the peak, the pause and the 20 % stop run through; then
``by_period(result.base, blocks)`` cuts that same run into periods for the report. For a strategy with selection run
``walk_forward`` first and give the continuous trial its ``selected`` list (variant per test fold).
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from vektorix.backtest import selection_stats
from vektorix.backtest.risk_guard import DAY_MS, RiskGuard, utc_day

#: Same as ``family_trials.TRADE_COLUMNS`` (tested); repeated so that this module does not import the engines.
TRADE_COLUMNS = ("entry_tick", "exit_tick", "entry_ms", "exit_ms", "side", "steps", "entry_px", "exit_px", "entry_booked", "exit_booked",
                 "stop_px", "exit_reason", "swap_weight", "gross_usd", "slippage_usd", "swap_usd", "commission_usd", "net_usd",
                 "initial_risk_usd")
COST_MULTS = (1.0, 1.25, 1.5)
GATE = {"pf_min": 1.1, "trades_min": 100, "dsr_min": 0.90, "cost_mult": 1.25, "max_dd": 0.20}  # owner decision 2026-12-30
MIN_DSR_DAYS = 30

Trade = dict[str, Any]


@dataclass(frozen=True)
class Fold:
    train_first: str
    train_last: str
    test_first: str
    test_last: str


@dataclass(frozen=True)
class Block:
    label: str
    first: str
    last: str


@dataclass(frozen=True)
class TrialRun:
    trades: Sequence[Any]
    daily_equity: Sequence[tuple[int, float]] | None = None  # (time of the mark in UTC ms, account equity), in order
    halted: bool | None = None  # the guard's 20 % stop; None = the run did not report it
    max_dd: float | None = None  # mark-to-market drawdown from the peak, inside the day too
    high: float | None = None  # highest and lowest equity of the run, inside the day too
    low: float | None = None
    quotes_ms: Sequence[NDArray[Any]] = ()  # quote times of every instrument, reaching past the end of the period

    @classmethod
    def from_guard(cls, trades: Sequence[Any], guard: RiskGuard, quotes_ms: Sequence[NDArray[Any]] = ()) -> TrialRun:
        """After ``guard.finish()``."""
        return cls(trades, guard.daily_equity or None, guard.halted, guard.max_dd_peak, guard.peak, guard.low, quotes_ms)


TrialFn = Callable[[str, str], "Sequence[Any] | TrialRun"]
Selector = Callable[[Mapping[str, Sequence[Trade]]], str]


@dataclass(frozen=True)
class PeriodStats:
    label: str
    trades: int
    net_usd: float
    profit_factor: float | None  # inf without a loss, None without a win and a loss
    max_dd: float  # fraction
    halted: bool | None


@dataclass(frozen=True)
class CostResult:
    """The stitched out-of-sample series at one cost multiple."""

    cost_mult: float
    trades: tuple[Trade, ...]  # trade journal in time order, with the ``period`` it belongs to
    daily_equity: tuple[tuple[int, float], ...]  # (day number, chained equity)
    daily_returns: tuple[float, ...]
    periods: tuple[PeriodStats, ...]
    net_usd: float
    profit_factor: float | None
    max_dd: float
    equity_basis: str  # "mtm" | "realised"
    halted: bool | None  # True: the 20 % stop fired in a period; None: some period did not report it


@dataclass(frozen=True)
class WalkForwardResult:
    by_cost: Mapping[float, CostResult]
    selected: tuple[str, ...]  # the chosen variant of each fold; empty for fixed blocks
    train_sharpes: Mapping[str, float]
    n_trials: int
    n_sharpes: int  # how many trial Sharpes the frozen specification requires
    dsr: float | None = None
    n_trial_sharpes: int = 0
    train_halted: tuple[tuple[str, ...], ...] = ()  # per fold, the variants that hit the 20 % stop in training

    @property
    def base(self) -> CostResult:
        return self.by_cost[1.0]


# ---------------------------------------------------------------------------------------------------------------------
# periods


def _month_index(m: str) -> int:
    d = dt.date.fromisoformat(m + "-01")
    return d.year * 12 + d.month - 1


def _month(i: int) -> str:
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


def span_ms(first: str, last: str) -> tuple[int, int]:
    """``[start, end)`` in UTC ms of a period given by its first and last month or day (both included)."""
    a = dt.date.fromisoformat(first if len(first) == 10 else first + "-01")
    if len(last) == 10:
        z = dt.date.fromisoformat(last) + dt.timedelta(days=1)
    else:
        z = dt.date.fromisoformat(_month(_month_index(last) + 1) + "-01")
    if a >= z:
        raise ValueError(f"empty period {first} .. {last}")
    epoch = dt.date(1970, 1, 1)
    return (a - epoch).days * DAY_MS, (z - epoch).days * DAY_MS


def folds(first: str, last: str, train_m: int, test_m: int) -> list[Fold]:
    """Rolling months: ``train_m`` of training, ``test_m`` of test, step ``test_m``. Leftover months join the last test."""
    if train_m < 1 or test_m < 1:
        raise ValueError("train_m and test_m must be >= 1")
    z = _month_index(last)
    starts = list(range(_month_index(first) + train_m, z - test_m + 2, test_m))
    return [Fold(_month(t - train_m), _month(t - 1), _month(t), _month(z if t == starts[-1] else t + test_m - 1)) for t in starts]


def _check_allowed(first: str, last: str, allowed: tuple[str, str] | None) -> None:
    if allowed is not None:
        (a, z), (lo, hi) = span_ms(first, last), span_ms(*allowed)
        if a < lo or z > hi:
            raise PermissionError(f"{first} .. {last} is outside the allowed window {allowed[0]} .. {allowed[1]}")


# ---------------------------------------------------------------------------------------------------------------------
# one replay


def _as_trade(row: Any) -> Trade:
    if isinstance(row, Mapping):
        return dict(row)
    if isinstance(row, (tuple, list)):
        return dict(zip(TRADE_COLUMNS, row, strict=True))
    return {k: getattr(row, k) for k in getattr(row, "__dataclass_fields__", TRADE_COLUMNS)}


def _run(trial_fn: TrialFn, first: str, last: str) -> TrialRun:
    start, end = span_ms(first, last)
    raw = trial_fn(first, last)
    run = raw if isinstance(raw, TrialRun) else TrialRun(raw)
    trades = sorted((_as_trade(r) for r in run.trades), key=lambda t: (t["exit_ms"], t["entry_ms"]))
    first_after = {int(q[k]) for q in run.quotes_ms if (k := int(np.searchsorted(q, end, side="left"))) < len(q)}
    for t in trades:
        if t["exit_reason"] == "END_OF_TEST" or t["exit_ms"] in first_after:
            t["exit_reason"] = "END_OF_FOLD"
        ok = start <= t["entry_ms"] < end and t["entry_ms"] <= t["exit_ms"]
        if not ok or (t["exit_ms"] >= end and (t["exit_reason"] != "END_OF_FOLD" or (first_after and t["exit_ms"] not in first_after))):
            raise ValueError(f"trade {t['entry_ms']} .. {t['exit_ms']} ({t['exit_reason']}) is outside {first} .. {last}")
        if not math.isfinite(t["net_usd"]):
            raise ValueError("net_usd must be finite")
    return replace(run, trades=trades)


def run_fold(trial_fn: TrialFn, fold: Fold, *, allowed: tuple[str, str] | None = None) -> tuple[Sequence[Trade], Sequence[Trade]]:
    """``(train_trades, test_trades)`` of one parameter set on one fold. This opens the test period of that set."""
    _check_allowed(fold.train_first, fold.train_last, allowed)
    _check_allowed(fold.test_first, fold.test_last, allowed)
    return _run(trial_fn, fold.train_first, fold.train_last).trades, _run(trial_fn, fold.test_first, fold.test_last).trades


# ---------------------------------------------------------------------------------------------------------------------
# statistics


def profit_factor(trades: Sequence[Trade]) -> float | None:
    win = math.fsum(max(t["net_usd"], 0.0) for t in trades)
    loss = -math.fsum(min(t["net_usd"], 0.0) for t in trades)
    if loss > 0:
        return win / loss
    return math.inf if win > 0 else None


def _daily_returns(run: TrialRun, first: str, last: str, start_balance: float, day_of: Callable[[int], int], days: str) -> dict[int, float]:
    """Return of every calendar day of the period (0 on a quiet day) plus any other day on which something was booked."""
    start, end = span_ms(first, last)
    level: dict[int, float] = {}
    if run.daily_equity is not None:
        for ts, eq in run.daily_equity:
            level[day_of(ts)] = eq
    else:
        balance = start_balance
        for t in run.trades:
            balance += t["net_usd"]
            level[day_of(t["exit_ms"])] = balance
    if any(not math.isfinite(v) for v in level.values()):
        raise ValueError("equity must be finite")
    calendar = {d for d in (day_of(ts) for ts in range(start, end, DAY_MS)) if days == "all" or (d + 3) % 7 < 5}  # 1970-01-01 = Thursday
    out: dict[int, float] = {}
    prev = start_balance
    for d in sorted(calendar | set(level)):
        now = max(level.get(d, prev), 0.0) if prev > 0 else 0.0  # a ruined account stays ruined
        out[d] = now / prev - 1.0 if prev > 0 else 0.0
        prev = now
    return out


def _chain(returns: Sequence[float], start: float) -> tuple[list[float], float]:
    equity, peak, worst, out = start, start, 0.0, []
    for r in returns:
        equity *= 1.0 + r
        peak = max(peak, equity)
        worst = max(worst, 1.0 - equity / peak)
        out.append(equity)
    return out, worst


def _stitch(runs: Sequence[tuple[str, str, str, TrialRun]], cost_mult: float, start_balance: float, day_of: Callable[[int], int],
            days: str) -> CostResult:
    merged: dict[int, float] = {}
    stats: list[PeriodStats] = []
    journal: list[Trade] = []
    scale, peak, worst = 1.0, start_balance, 0.0  # of the chained account
    for label, first, last, run in runs:
        r = _daily_returns(run, first, last, start_balance, day_of, days)
        curve, dd = _chain(list(r.values()), start_balance)
        dd = max(dd, run.max_dd or 0.0)
        low = min([*curve, start_balance if run.low is None else run.low])
        high = max([*curve, start_balance if run.high is None else run.high])
        # a drop is either inside this period (dd) or from the peak of an earlier period to the low of this one
        worst = max(worst, dd, 1.0 - max(low, 0.0) * scale / peak)
        peak = max(peak, high * scale)
        scale *= curve[-1] / start_balance
        stats.append(PeriodStats(label, len(run.trades), math.fsum(t["net_usd"] for t in run.trades), profit_factor(run.trades), dd,
                                 run.halted))
        for d, x in r.items():  # an END_OF_FOLD exit may be booked on the first day of the next period
            merged[d] = (1.0 + merged.get(d, 0.0)) * (1.0 + x) - 1.0
        journal += [{**t, "period": label} for t in run.trades]
    order = sorted(merged)
    returns = [merged[d] for d in order]
    equity = _chain(returns, start_balance)[0]
    basis = "mtm" if runs and all(run.daily_equity is not None for *_, run in runs) else "realised"
    flags = [p.halted for p in stats]
    halted = True if True in flags else None if None in flags else False
    return CostResult(cost_mult, tuple(journal), tuple(zip(order, equity, strict=True)), tuple(returns), tuple(stats),
                      math.fsum(t["net_usd"] for t in journal), profit_factor(journal), worst, basis, halted)


def by_period(result: CostResult, blocks: Sequence[Block], *, day_of: Callable[[int], int] = utc_day) -> tuple[PeriodStats, ...]:
    """Report view of one continuous run: trades by exit time, drawdown from day-end equity inside each block. Not for the gate.

    ``day_of`` must be the one of the run. An END_OF_FOLD exit just after the last block belongs to that block.
    """
    spans = [span_ms(b.first, b.last) for b in blocks]
    if not spans or any(spans[k + 1][0] < spans[k][1] for k in range(len(spans) - 1)):
        raise ValueError("blocks must be in order and must not overlap")
    out: list[PeriodStats] = []
    for k, (b, (start, end)) in enumerate(zip(blocks, spans, strict=True)):
        final = k == len(blocks) - 1
        trades = [t for t in result.trades if start <= t["exit_ms"] and (t["exit_ms"] < end or (final and t["entry_ms"] < end))]
        lo, hi = day_of(start), day_of(end)
        rets = [x for (d, _), x in zip(result.daily_equity, result.daily_returns, strict=True) if lo <= d and (d < hi or final)]
        out.append(PeriodStats(b.label, len(trades), math.fsum(t["net_usd"] for t in trades), profit_factor(trades), _chain(rets, 1.0)[1],
                               None))
    if sum(p.trades for p in out) != len(result.trades):
        raise ValueError("the blocks do not cover every trade of the run")
    return tuple(out)


def _dsr(returns: Sequence[float], trial_sharpes: Sequence[float], n_trials: int, n_sharpes: int) -> float | None:
    if len(trial_sharpes) < n_sharpes or not all(math.isfinite(x) for x in trial_sharpes) or len(returns) < MIN_DSR_DAYS or float(np.std(returns)) == 0.0:
        return None
    r = selection_stats.deflated_sharpe_ratio(list(returns), list(trial_sharpes), n_trials)
    sr0 = selection_stats.expected_max_sharpe(max(r.var_trial_sharpe_daily, 1.0 / r.n_obs), n_trials)
    return selection_stats.probabilistic_sharpe_ratio(r.sr_daily, sr0, r.n_obs, r.skew, r.kurt)


def with_dsr(result: WalkForwardResult, trial_sharpes: Sequence[float]) -> WalkForwardResult:
    """The same result with the DSR deflated by the per-day Sharpes of every registered trial."""
    return replace(result, dsr=_dsr(result.base.daily_returns, trial_sharpes, result.n_trials, result.n_sharpes),
                   n_trial_sharpes=len(trial_sharpes))


def _finish(result: WalkForwardResult, trial_sharpes: Sequence[float] | None) -> WalkForwardResult:
    return result if trial_sharpes is None else with_dsr(result, trial_sharpes)


def _check_run(start_balance: float, n_sharpes: int, cost_mults: Sequence[float], days: str, periods: Sequence[tuple[str, str]],
               allowed: tuple[str, str] | None) -> None:
    if not (math.isfinite(start_balance) and start_balance > 0):
        raise ValueError("start_balance must be positive")
    if n_sharpes < 2:
        raise ValueError("n_sharpes is the number of registered trials of the hypothesis, at least 2")
    if 1.0 not in cost_mults:
        raise ValueError("cost_mults must contain 1.0")
    if days not in ("weekdays", "all"):
        raise ValueError("days must be 'weekdays' (FX) or 'all' (crypto)")
    if not periods:
        raise ValueError("no periods")
    spans = [span_ms(a, z) for a, z in periods]
    if any(spans[k + 1][0] < spans[k][1] for k in range(len(spans) - 1)):
        raise ValueError("test periods must be in order and must not overlap")
    for a, z in periods:
        _check_allowed(a, z, allowed)


# ---------------------------------------------------------------------------------------------------------------------
# the two modes


def by_expectancy_r(default: str, min_trades: int = 20) -> Selector:
    """F6 rule: highest mean net R in training; fewer than ``min_trades`` for any variant, or a tie, gives ``default``."""

    def select(train: Mapping[str, Sequence[Trade]]) -> str:
        if any(len(ts) < max(min_trades, 1) for ts in train.values()):
            return default
        score = {v: math.fsum(t["net_usd"] / t["initial_risk_usd"] for t in ts) / len(ts) for v, ts in train.items()}
        best = [v for v, s in score.items() if s == max(score.values())]
        return best[0] if len(best) == 1 else default

    return select


def walk_forward(make_trial: Callable[[str, float], TrialFn], variants: Sequence[str], fold_list: Sequence[Fold], select: Selector, *,
                 start_balance: float, n_trials: int, n_sharpes: int, trial_sharpes: Sequence[float] | None = None,
                 allowed: tuple[str, str] | None = None, cost_mults: Sequence[float] = COST_MULTS,
                 day_of: Callable[[int], int] = utc_day, days: str = "weekdays") -> WalkForwardResult:
    """Rolling mode: ``make_trial(variant, cost_mult)`` gives the ``trial_fn``; ``select(train trades by variant)`` the choice."""
    _check_run(start_balance, n_sharpes, cost_mults, days, [(f.test_first, f.test_last) for f in fold_list], allowed)
    for f in fold_list:
        _check_allowed(f.train_first, f.train_last, allowed)
        if span_ms(f.train_first, f.train_last)[1] > span_ms(f.test_first, f.test_last)[0]:
            raise ValueError(f"training overlaps the test period: {f}")
    runs: dict[float, list[tuple[str, str, str, TrialRun]]] = {c: [] for c in cost_mults}
    train_returns: dict[str, dict[int, float]] = {v: {} for v in variants}
    selected: list[str] = []
    train_halted: list[tuple[str, ...]] = []
    for f in fold_list:
        train = {v: _run(make_trial(v, 1.0), f.train_first, f.train_last) for v in variants}
        for v, run in train.items():  # overlapping training windows: every day counts once
            for d, r in _daily_returns(run, f.train_first, f.train_last, start_balance, day_of, days).items():
                train_returns[v].setdefault(d, r)
        train_halted.append(tuple(v for v, run in train.items() if run.halted))
        choice = select({v: run.trades for v, run in train.items()})
        if choice not in train:
            raise ValueError(f"the selector returned an unknown variant {choice!r}")
        selected.append(choice)
        for c in cost_mults:
            runs[c].append((f"{f.test_first}..{f.test_last}", f.test_first, f.test_last, _run(make_trial(choice, c), f.test_first, f.test_last)))
    by_cost = {c: _stitch(r, c, start_balance, day_of, days) for c, r in runs.items()}
    sharpes = {v: float(selection_stats.daily_sharpe(np.array(list(r.values()))[:, None])[0]) for v, r in train_returns.items()}
    return _finish(WalkForwardResult(by_cost, tuple(selected), sharpes, n_trials, n_sharpes, train_halted=tuple(train_halted)), trial_sharpes)


def evaluate_blocks(make_trial: Callable[[float], TrialFn], blocks: Sequence[Block], *, start_balance: float, n_trials: int, n_sharpes: int,
                    trial_sharpes: Sequence[float] | None = None, allowed: tuple[str, str] | None = None,
                    cost_mults: Sequence[float] = COST_MULTS, day_of: Callable[[int], int] = utc_day,
                    days: str = "weekdays") -> WalkForwardResult:
    """Fixed mode, nothing is selected: ``make_trial(cost_mult)`` gives the ``trial_fn``, replayed on each block."""
    _check_run(start_balance, n_sharpes, cost_mults, days, [(b.first, b.last) for b in blocks], allowed)
    by_cost = {c: _stitch([(b.label, b.first, b.last, _run(make_trial(c), b.first, b.last)) for b in blocks], c, start_balance, day_of, days)
               for c in cost_mults}
    return _finish(WalkForwardResult(by_cost, (), {}, n_trials, n_sharpes), trial_sharpes)


def demo_gate(result: WalkForwardResult) -> dict[str, Any]:
    """The owner's five conditions and "never stopped at 20 %" (x1.0 and x1.25); ``ok`` only when all hold. A missing value fails."""
    base = result.base
    stressed = result.by_cost.get(GATE["cost_mult"])
    checks = {"profit_factor": base.profit_factor is not None and base.profit_factor >= GATE["pf_min"],
              "trades": len(base.trades) >= GATE["trades_min"],
              "dsr": result.dsr is not None and result.dsr >= GATE["dsr_min"],
              "cost_x1.25_profitable": stressed is not None and stressed.net_usd > 0,
              "max_dd": base.max_dd <= GATE["max_dd"],
              "not_halted": base.halted is False,
              "cost_x1.25_not_halted": stressed is not None and stressed.halted is False}
    return {"ok": all(checks.values()), "checks": checks}
