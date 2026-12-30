"""Trades, equity curve and the metric table of VALIDATION_PLAN section 5, computed from the decision logs.

One module, pure functions, no randomness, no global state. The only I/O is ``load_run`` (reads the files that
``scripts/trial_run.py --mode full`` wrote); tick data is never read here: the caller passes the day-end quotes.

Layout of the logs this module understands (``Log.events`` rows; the first eight columns are common to all four):
    (tick index, ts_ms, kind, side, price, stop, lot steps, reason, ...tail)
    turtle   8 columns, no tail                     kinds ENTRY EXIT SKIP
    breakout 9 columns, tail = tp                    kinds ENTRY EXIT SKIP
    troika   9 columns, tail = tp                    kinds ENTRY EXIT SKIP MODIFY
    nr       12 columns, tail = tp, box_hi, box_lo, box_left   kinds ENTRY EXIT SKIP PENDING CANCEL
``Log.costs`` rows, one per closed position: (exit tick index, entry slip points, exit slip points, swap weight,
swap_usd, commission_usd). ``swap_usd`` is signed as the ledger books it (negative = cost); ``commission_usd`` is a
positive amount that the ledger subtracts.

How the ledger books a closed position (``costs.py``; identical in the four references)::

    balance += side * (exit_booked - entry_booked) * steps * step_value + swap_usd - commission_usd

where ``booked`` prices include the slippage (a buy is booked higher, a sell lower, by the slip) and
``step_value = contract_size * lot_step / 10**digits``. ``Trade.net_usd`` uses exactly this expression, in this order,
so ``start_balance + cumulative net`` is bit-for-bit the ledger balance (up to the 6 decimals of the CSV files).

Sign convention (plan 14.2): every cost is negative and every credit positive in a ``Trade``; hence
``net = gross + slippage + swap + commission`` with ``commission_usd <= 0``. ``gross_usd`` uses the RAW (logged)
prices, ``slippage_usd`` is the price difference that the slippage costs, ``swap_usd`` is the ledger's swap.

Conventions (each one is a choice where the plan text is not exact; see the docstrings of the functions):
* a trade is a win when ``net_usd > 1e-9``, a loss when ``net_usd < -1e-9``, otherwise a zero trade;
* the equity curve is sampled at DAY ENDS only, so the maximum equity drawdown is a lower bound of the true
  intraday maximum;
* swap is booked at close in this ledger, so a position that is open at a day end carries no accrued swap.
"""

from __future__ import annotations

import bisect
import gzip
import hashlib
import itertools
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest import costs as cost_model
from vektorix.backtest import mt5_ticks as mt

#: Column count of an ``events`` row per strategy (module prefix as written by ``trial_run.py``).
EVENT_ARITY = {"turtle": 8, "breakout": 9, "troika": 9, "nr": 12}
COST_ARITY = 6
EVENT_KINDS = frozenset({"ENTRY", "EXIT", "SKIP", "CANCEL", "PENDING", "MODIFY"})
CONTRACT_SIZE = {"EURUSD": 100_000.0, "GBPUSD": 100_000.0, "XAUUSD": 100.0}

RECON_TOLERANCE = 1e-9  # plan 14.2, Nautilus / unrounded side
ZERO_TOLERANCE = 1e-9  # |net| at or below this many USD is a zero trade
TRADING_DAYS = 252
MIN_STD = 1e-12  # a daily-return standard deviation at or below this is treated as zero variance
MS_HOUR = 3_600_000
DAY_MS = 86_400_000
_CLOCK_BLOCK = 4_000_000


class LogError(ValueError):
    """The decision log is not a valid sequence of positions (unpaired, out-of-order or inconsistent rows)."""


@dataclass(frozen=True)
class Trade:
    """One closed position. Prices are integers in points, money is in the account currency (USD)."""

    entry_tick: int
    exit_tick: int
    entry_ms: int  # UTC ms
    exit_ms: int  # UTC ms
    side: int  # +1 long, -1 short
    steps: int  # lot steps
    entry_px: int  # raw (logged) fill price
    exit_px: int
    entry_booked: int  # ledger price: raw moved against the trade by the slippage
    exit_booked: int
    stop_px: int  # the initial stop of the ENTRY row (the level the size was computed from)
    exit_reason: str
    swap_weight: int
    step_value: float  # account currency per point for one lot step
    gross_usd: float  # side * (exit_px - entry_px) * steps * step_value, raw prices, no costs
    slippage_usd: float  # <= 0
    swap_usd: float  # signed: negative = cost
    commission_usd: float  # <= 0
    net_usd: float  # the ledger arithmetic, see the module docstring
    initial_risk_usd: float  # |entry_px - stop_px| * steps * step_value
    r_multiple: float | None  # net_usd / initial_risk_usd, None when the initial risk is not positive

    @property
    def holding_ms(self) -> int:
        return self.exit_ms - self.entry_ms


def _int(x: Any) -> int:
    return int(x)


def trades_from_log(strategy: str, events: Sequence[Sequence[Any]], costs: Sequence[Sequence[Any]], digits: int,
                    contract_size: float, lot_step: float = 0.01) -> list[Trade]:
    """Pair every ENTRY with its EXIT and the k-th closed position with the k-th ``costs`` row.

    Strict: an EXIT without an open position, an ENTRY while a position is open, a position still open at the end
    of the log, a side / size mismatch between the two rows, an exit before the entry, a wrong column count, an
    unknown event kind, a ``costs`` row whose exit tick index differs from the EXIT row's, or a different number of
    positions and ``costs`` rows all raise ``LogError``. SKIP / CANCEL / PENDING / MODIFY rows are checked for their
    column count and ignored. Exit and entry on the same tick (a reversal) are legal: the EXIT row comes first.
    """
    arity = EVENT_ARITY.get(strategy)
    if arity is None:
        raise LogError(f"unknown strategy {strategy!r}, expected one of {sorted(EVENT_ARITY)}")
    step_value = contract_size * lot_step / 10**digits  # same expression as the references' ledger
    cost_rows = [tuple(r) for r in costs]
    for r in cost_rows:
        if len(r) != COST_ARITY:
            raise LogError(f"costs row has {len(r)} columns, expected {COST_ARITY}: {r}")
    pairs: list[tuple[tuple[Any, ...], tuple[Any, ...]]] = []
    open_row: tuple[Any, ...] | None = None
    last_exit_tick = -1
    for raw in events:
        row = tuple(raw)
        if len(row) != arity:
            raise LogError(f"{strategy} event row has {len(row)} columns, expected {arity}: {row}")
        kind = row[2]
        if kind not in EVENT_KINDS:
            raise LogError(f"unknown event kind {kind!r}: {row}")
        if kind == "ENTRY":
            if open_row is not None:
                raise LogError(f"ENTRY at tick {row[0]} while the position of tick {open_row[0]} is still open")
            if row[0] < last_exit_tick:
                raise LogError(f"ENTRY at tick {row[0]} is before the previous EXIT at tick {last_exit_tick}")
            open_row = row
        elif kind == "EXIT":
            if open_row is None:
                raise LogError(f"EXIT at tick {row[0]} without an open position")
            if row[3] != open_row[3] or row[6] != open_row[6]:
                raise LogError(f"EXIT at tick {row[0]} does not match the ENTRY at tick {open_row[0]} (side or size)")
            if row[0] < open_row[0] or row[1] < open_row[1]:
                raise LogError(f"EXIT at tick {row[0]} is before the ENTRY at tick {open_row[0]}")
            pairs.append((open_row, row))
            last_exit_tick = row[0]
            open_row = None
    if open_row is not None:
        raise LogError(f"the position opened at tick {open_row[0]} is never closed")
    if len(pairs) != len(cost_rows):
        raise LogError(f"{len(pairs)} closed positions but {len(cost_rows)} costs rows")

    out: list[Trade] = []
    for k, ((ent, ext), crow) in enumerate(zip(pairs, cost_rows, strict=True)):
        if _int(crow[0]) != _int(ext[0]):
            raise LogError(f"costs row {k} belongs to exit tick {crow[0]}, the EXIT row is at tick {ext[0]}")
        side = 1 if ent[3] == "L" else -1 if ent[3] == "S" else 0
        if side == 0:
            raise LogError(f"ENTRY at tick {ent[0]}: side {ent[3]!r} is neither L nor S")
        steps = _int(ent[6])
        if steps <= 0:
            raise LogError(f"ENTRY at tick {ent[0]}: {steps} lot steps")
        entry_px, exit_px, stop_px = _int(ent[4]), _int(ext[4]), _int(ent[5])
        entry_slip, exit_slip, weight = _int(crow[1]), _int(crow[2]), _int(crow[3])
        swap, commission = float(crow[4]), float(crow[5])
        if entry_slip < 0 or exit_slip < 0 or weight < 0 or commission < 0:
            raise LogError(f"costs row {k} has a negative slip, weight or commission: {crow}")
        # a buy is booked higher, a sell lower, by the slip: long enters by buying and exits by selling
        entry_booked = entry_px + side * entry_slip
        exit_booked = exit_px - side * exit_slip
        gross = side * (exit_px - entry_px) * steps * step_value
        slippage = -(entry_slip + exit_slip) * steps * step_value
        net = side * (exit_booked - entry_booked) * steps * step_value + swap - commission  # the ledger expression
        risk = abs(entry_px - stop_px) * steps * step_value
        out.append(Trade(
            entry_tick=_int(ent[0]), exit_tick=_int(ext[0]), entry_ms=_int(ent[1]), exit_ms=_int(ext[1]), side=side,
            steps=steps, entry_px=entry_px, exit_px=exit_px, entry_booked=entry_booked, exit_booked=exit_booked,
            stop_px=stop_px, exit_reason=str(ext[7]), swap_weight=weight, step_value=step_value, gross_usd=gross,
            slippage_usd=slippage, swap_usd=swap, commission_usd=-commission, net_usd=net, initial_risk_usd=risk,
            r_multiple=(net / risk) if risk > 0 else None))
    return out


@dataclass(frozen=True)
class Reconciliation:
    """Result of ``reconcile``. ``ok`` is the conjunction of the two checks below."""

    n_trades: int
    max_abs_residual: float  # max |net - (gross + slippage + swap + commission)| over the trades (plan 14.2)
    tolerance: float
    worst_index: int | None  # trade with the largest identity residual
    max_model_residual: float | None  # vs the cost model (swap, commission, fixed slip), None when no model was given
    model_mismatches: int  # trades whose swap weight or fixed slip differs from the model
    ok: bool


def reconcile(trades: Sequence[Trade], model: cost_model.Costs | None = None, lot_step: float = 0.01,
              tolerance: float = RECON_TOLERANCE) -> Reconciliation:
    """Cost reconciliation of plan section 14.2: ``net_i = gross_i + slippage_i + swap_i + commission_i``.

    The residual is taken with the plan's sign convention (costs negative, credits positive) and must stay within
    ``tolerance`` (1e-9, the unrounded-ledger value of the plan). The identity alone cannot see a wrong cost row (the
    net uses the same row), so when the cost ``model`` (the scenario with its rollover calendar) is supplied, every
    trade's swap weight, swap USD, commission USD and, where the scenario has a fixed slip (no spread-dependent
    part), both slips are ALSO recomputed from the model; ``max_model_residual`` is the largest USD difference and
    ``model_mismatches`` counts trades whose integer swap weight or slip differs. Never raises on a bad value: read
    ``ok``; ``assert_reconciled`` raises.
    """
    worst, worst_i = 0.0, None
    for i, t in enumerate(trades):
        res = abs(t.net_usd - (t.gross_usd + t.slippage_usd + t.swap_usd + t.commission_usd))
        if res > worst or worst_i is None:
            worst, worst_i = res, i
    model_res: float | None = None
    mismatches = 0
    if model is not None:
        model_res = 0.0
        sc = model.scenario
        fixed_slip = sc.slip_spread_mult == 0.0
        for t in trades:
            weight = model.swap_weight(t.entry_ms, t.exit_ms)
            if weight != t.swap_weight:
                mismatches += 1
            swap = model.swap_usd(t.side, weight, t.steps, t.step_value)
            model_res = max(model_res, abs(t.swap_usd - swap), abs(-t.commission_usd - model.commission_usd(t.steps, lot_step)))
            entry_slip, exit_slip = abs(t.entry_booked - t.entry_px), abs(t.exit_booked - t.exit_px)
            if (fixed_slip and (entry_slip != sc.slip_points or exit_slip != sc.slip_points)) or min(entry_slip, exit_slip) < sc.slip_points:
                mismatches += 1
    ok = worst <= tolerance and (model_res is None or (model_res <= tolerance and mismatches == 0))
    return Reconciliation(len(trades), worst, tolerance, worst_i, model_res, mismatches, ok)


def assert_reconciled(trades: Sequence[Trade], model: cost_model.Costs | None = None, lot_step: float = 0.01,
                      tolerance: float = RECON_TOLERANCE) -> Reconciliation:
    """``reconcile`` that raises ``ValueError`` (plan: ``UNEXPLAINED``) when the result is not ok."""
    rec = reconcile(trades, model, lot_step, tolerance)
    if not rec.ok:
        raise ValueError(f"UNEXPLAINED cost reconciliation: {rec}")
    return rec


def balance_curve(trades: Sequence[Trade], start_balance: float) -> list[tuple[int, float]]:
    """Realised balance after each trade: ``[(exit_ms, balance), ...]`` in trade order; steps at every exit.

    The balance before the first trade is ``start_balance`` and is not repeated in the list.
    """
    out: list[tuple[int, float]] = []
    balance = start_balance
    for t in trades:
        balance += t.net_usd
        out.append((t.exit_ms, balance))
    return out


def daily_equity(trades: Sequence[Trade], start_balance: float, day_end_ms: Sequence[int] | np.ndarray,
                 day_end_bid: Sequence[int] | np.ndarray, day_end_ask: Sequence[int] | np.ndarray, step_value: float) -> list[float]:
    """Mark-to-market equity at every day end: realised balance + value of the position that is open at that instant.

    ``day_end_ms[k]`` is the UTC time of the last quote of day ``k`` and ``day_end_bid[k]`` / ``day_end_ask[k]`` that
    quote, in points (the stressed quotes when the run used a stress scenario). A trade counts as closed at day end
    ``d`` when ``exit_ms <= d`` (its net is in the balance) and as open when ``entry_ms <= d < exit_ms``. An open long
    is marked at the BID, an open short at the ASK: ``side * (mark - entry_booked) * steps * step_value`` with the
    BOOKED entry price (what the ledger paid, slippage included). Nothing is deducted for swap, commission or the
    exit slippage that have not been booked yet: in this ledger they are all booked at close, so equity at a day
    end is the ledger balance plus the open price result. Trades must be in exit order and must not overlap.
    """
    ends = [int(x) for x in day_end_ms]
    bids, asks = [int(x) for x in day_end_bid], [int(x) for x in day_end_ask]
    if not (len(ends) == len(bids) == len(asks)):
        raise ValueError("day_end_ms, day_end_bid and day_end_ask must have the same length")
    if any(nxt <= prev for prev, nxt in itertools.pairwise(ends)):
        raise ValueError("day_end_ms must be strictly increasing")
    exits = [t.exit_ms for t in trades]
    if any(nxt < prev for prev, nxt in itertools.pairwise(exits)):
        raise ValueError("trades must be in exit order")
    if any(trades[k + 1].entry_ms < trades[k].exit_ms for k in range(len(trades) - 1)):
        raise ValueError("trades overlap: a position was opened before the previous one closed")
    prefix = [start_balance]
    for t in trades:
        prefix.append(prefix[-1] + t.net_usd)
    out: list[float] = []
    for d, bid, ask in zip(ends, bids, asks, strict=True):
        closed = bisect.bisect_right(exits, d)
        equity = prefix[closed]
        if closed < len(trades) and trades[closed].entry_ms <= d:
            t = trades[closed]
            mark = bid if t.side > 0 else ask
            equity += t.side * (mark - t.entry_booked) * t.steps * step_value
        out.append(equity)
    return out


def day_ends_from_ticks(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, boundary: str = "ny17") -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The last quote of every day: ``(time ms, bid, ask)`` arrays, one entry per day that has ticks.

    ``boundary="ny17"``: a day runs from 17:00 to 17:00 New York time all year (the project's NY-close clock of
    ``mt5_ticks.ny_close_server_ms_np``: New York wall time + 7 h, day = floor(ms / 86 400 000)). ``"utc"``: UTC
    midnight. Ticks must be time-ordered; the first and the last day may be partial. Days without ticks are absent.
    """
    ts = np.asarray(ts_ms, dtype=np.int64)
    n = len(ts)
    if n == 0 or len(bid) != n or len(ask) != n:
        raise ValueError("ticks must be non-empty and of equal length")
    if boundary == "utc":
        day = ts // DAY_MS
    elif boundary == "ny17":
        day = np.empty(n, dtype=np.int64)
        for s in range(0, n, _CLOCK_BLOCK):
            day[s:s + _CLOCK_BLOCK] = mt.ny_close_server_ms_np(ts[s:s + _CLOCK_BLOCK]) // DAY_MS
    else:
        raise ValueError(f"boundary must be 'ny17' or 'utc', got {boundary!r}")
    step = np.diff(day)
    if (step < 0).any():
        raise ValueError("the day number goes backwards: ticks are not time-ordered")
    idx = np.append(np.flatnonzero(step != 0), n - 1)
    return ts[idx], np.asarray(bid)[idx], np.asarray(ask)[idx]


# ---------------------------------------------------------------------------------------------------------------------
# metrics


def _finite(x: float | None) -> float | None:
    """JSON-safe float: ``None`` for NaN / inf, a plain ``float`` otherwise."""
    if x is None:
        return None
    v = float(x)
    return v if math.isfinite(v) else None


def _mean(xs: Sequence[float]) -> float | None:
    return math.fsum(xs) / len(xs) if xs else None


def _drawdown(series: Sequence[float]) -> tuple[float | None, float]:
    """(max drawdown in percent of the running peak, max drawdown in USD) of a series that starts with its base value.

    The two maxima are taken independently (they may occur at different times). Percent is ``None`` when the peak at
    the worst point is not positive.
    """
    peak = series[0]
    worst_usd = 0.0
    worst_pct: float | None = 0.0
    for v in series:
        peak = max(peak, v)
        drop = peak - v
        worst_usd = max(worst_usd, drop)
        if peak > 0:
            if worst_pct is not None:
                worst_pct = max(worst_pct, drop / peak * 100.0)
        elif drop > 0:
            worst_pct = None
    return worst_pct, worst_usd


def _month_key(ms: int) -> str:
    d = datetime.fromtimestamp(ms / 1000, UTC)
    return f"{d.year:04d}-{d.month:02d}"


def _next_month(key: str) -> str:
    y, m = int(key[:4]), int(key[5:])
    return f"{y:04d}-{m + 1:02d}" if m < 12 else f"{y + 1:04d}-01"


def monthly_returns(trades: Sequence[Trade], start_balance: float) -> list[dict[str, Any]]:
    """Realised result per calendar month (UTC month of the EXIT), from the first to the last month that has an exit.

    Months in between without an exit are listed with 0 trades and a 0 result. ``return_pct`` is the month's net USD
    over the realised balance at the START of that month (``start_balance`` plus the net of every trade that exited
    in an earlier month), in percent. A position that is open at a month end contributes nothing until it closes.
    """
    if not trades:
        return []
    by_month: dict[str, list[float]] = {}
    for t in trades:
        by_month.setdefault(_month_key(t.exit_ms), []).append(t.net_usd)
    key, last = min(by_month), max(by_month)
    out: list[dict[str, Any]] = []
    balance = start_balance
    while True:
        nets = by_month.get(key, [])
        net = math.fsum(nets)
        out.append({"month": key, "trades": len(nets), "net_usd": _finite(net),
                    "return_pct": _finite(net / balance * 100.0) if balance > 0 else None})
        balance += net
        if key == last:
            return out
        key = _next_month(key)


def metrics(trades: Sequence[Trade], daily_equity: Sequence[float], start_balance: float) -> dict[str, Any]:
    """Every metric of plan section 5 that needs no Monte Carlo and no multi-trial input. JSON-safe.

    Undefined values are ``None``, never NaN / inf. With 0 trades every trade statistic is ``None`` (counts, net
    profit, streak and drawdowns are 0). ``daily_equity`` is the mark-to-market equity at each day end (see
    ``daily_equity()``); only days that the caller passes are used, so the caller must restrict it to the trading
    window (days before the first possible entry would add zero returns and flatter the Sharpe ratio).

    Trade classes: win ``net > 1e-9``, loss ``net < -1e-9``, zero otherwise (USD).
    * ``win_rate`` = wins / all trades, ``zero_rate`` = zeros / all trades; ``avg_win_usd`` = mean net of the wins,
      ``avg_loss_usd`` = mean |net| of the losses (a positive number); ``payoff_ratio`` = avg win / avg loss (None
      without a win or without a loss).
    * ``expectancy_usd`` = mean net over ALL trades (= P_w AvgWin - P_l AvgLoss with the zeros counted in the
      denominator); ``expectancy_r`` = mean of ``net / initial_risk_usd``, None when any trade has no initial risk.
    * ``profit_factor`` = sum of wins / |sum of losses|. Without a loss it is undefined: ``None`` and
      ``profit_factor_no_loss`` True when there is at least one win; 0 wins and 0 losses: ``None`` and flag False;
      losses but no win: 0.0.
    * ``net_profit_usd`` = sum of nets; ``net_return_pct`` = that over ``start_balance``.
    * Sharpe / Sortino: daily simple returns ``r_k = E_k / E_(k-1) - 1`` with ``E_0 = start_balance`` and ``E_k`` the
      k-th element of ``daily_equity``. EVERY supplied day counts, including days on which nothing changed
      (return 0). ``sharpe = mean(r) / std(r, ddof=1) * sqrt(252)``, risk-free rate 0. ``sortino = mean(r) /
      downside_deviation * sqrt(252)`` with ``downside_deviation = sqrt(mean(min(r, 0)**2))`` over all days (target 0).
      ``sortino_neg_std`` is the literal reading of the plan ("the std of the negative daily returns"): the sample
      std (ddof 1) of the days with ``r < 0`` only, ``mean(r)`` over all days in the numerator. Needs at least two
      days (Sharpe) / two negative days (``sortino_neg_std``); a zero deviation gives ``None``.
    * Drawdowns: equity series = ``[start_balance] + daily_equity`` (peak includes the start); balance series =
      ``[start_balance]`` + the balance after each trade. ``max_*_dd_pct`` = max over time of (peak - value) / peak
      x 100, ``max_*_dd_usd`` = max of (peak - value); the two maxima may occur at different times. The equity
      drawdown is sampled at day ends only, so it is a lower bound of the intraday maximum. ``None`` when no day was
      supplied.
    * ``recovery_factor`` = ``net_profit_usd`` / ``max_equity_dd_usd``, None when that drawdown is 0 or undefined.
    * ``avg_holding_hours`` = mean (exit - entry) in hours. ``longest_losing_streak`` = most consecutive trades with
      net < -1e-9 in exit order (a zero or a win ends the streak).
    * ``monthly_returns``: see ``monthly_returns``.
    """
    n = len(trades)
    nets = [t.net_usd for t in trades]
    wins = [x for x in nets if x > ZERO_TOLERANCE]
    losses = [x for x in nets if x < -ZERO_TOLERANCE]
    n_zero = n - len(wins) - len(losses)
    sum_wins, sum_losses = math.fsum(wins), math.fsum(losses)
    net_profit = math.fsum(nets)
    avg_win = _mean(wins)
    avg_loss = -sum_losses / len(losses) if losses else None
    payoff = avg_win / avg_loss if avg_win is not None and avg_loss else None
    pf = sum_wins / -sum_losses if losses else None
    r_list = [t.r_multiple for t in trades]
    expectancy_r = _mean([r for r in r_list if r is not None]) if n and all(r is not None for r in r_list) else None

    streak = longest = 0
    for x in nets:
        streak = streak + 1 if x < -ZERO_TOLERANCE else 0
        longest = max(longest, streak)

    equity = [float(x) for x in daily_equity]
    sharpe = sortino = sortino_neg_std = None
    rets: list[float] = []
    prev = start_balance
    usable = True
    for e in equity:
        if prev <= 0:
            usable = False
            break
        rets.append(e / prev - 1.0)
        prev = e
    if usable and len(rets) >= 2:
        mean_r = math.fsum(rets) / len(rets)
        std = math.sqrt(math.fsum((r - mean_r) ** 2 for r in rets) / (len(rets) - 1))
        ann = math.sqrt(TRADING_DAYS)
        if std > MIN_STD:
            sharpe = mean_r / std * ann
        down = math.sqrt(math.fsum(min(r, 0.0) ** 2 for r in rets) / len(rets))
        if down > MIN_STD:
            sortino = mean_r / down * ann
        neg = [r for r in rets if r < 0.0]
        if len(neg) >= 2:
            mean_neg = math.fsum(neg) / len(neg)
            std_neg = math.sqrt(math.fsum((r - mean_neg) ** 2 for r in neg) / (len(neg) - 1))
            if std_neg > MIN_STD:
                sortino_neg_std = mean_r / std_neg * ann

    eq_dd_pct: float | None = None
    eq_dd_usd: float | None = None
    if equity:
        eq_dd_pct, eq_dd_usd = _drawdown([start_balance, *equity])
    bal_series = [start_balance] + [b for _, b in balance_curve(trades, start_balance)]
    bal_dd_pct, bal_dd_usd = _drawdown(bal_series)
    recovery = net_profit / eq_dd_usd if eq_dd_usd else None

    out: dict[str, Any] = {
        "n_trades": n,
        "n_wins": len(wins),
        "n_losses": len(losses),
        "n_zero": n_zero,
        "win_rate": len(wins) / n if n else None,
        "zero_rate": n_zero / n if n else None,
        "avg_win_usd": avg_win,
        "avg_loss_usd": avg_loss,
        "payoff_ratio": payoff,
        "expectancy_usd": net_profit / n if n else None,
        "expectancy_r": expectancy_r,
        "profit_factor": pf,
        "profit_factor_no_loss": bool(wins) and not losses,
        "net_profit_usd": net_profit,
        "net_return_pct": net_profit / start_balance * 100.0 if start_balance > 0 else None,
        "final_balance_usd": start_balance + net_profit,
        "n_days": len(equity),
        "sharpe": sharpe,
        "sortino": sortino,
        "sortino_neg_std": sortino_neg_std,
        "max_equity_dd_pct": eq_dd_pct,
        "max_equity_dd_usd": eq_dd_usd,
        "max_balance_dd_pct": bal_dd_pct,
        "max_balance_dd_usd": bal_dd_usd,
        "recovery_factor": recovery,
        "avg_holding_hours": _mean([t.holding_ms / MS_HOUR for t in trades]),
        "longest_losing_streak": longest,
        "monthly_returns": monthly_returns(trades, start_balance),
    }
    for key, value in list(out.items()):
        if isinstance(value, float):
            out[key] = _finite(value)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# loading one trial_run.py --mode full output


def _event_types(strategy: str) -> list[type]:
    head: list[type] = [int, int, str, str, int, int, int, str]
    tail = {"turtle": 0, "breakout": 1, "troika": 1, "nr": 4}[strategy]
    return head + [int] * tail


def _read_rows(path: Path, expect_rows: int, expect_sha: str, types: list[type]) -> list[tuple[Any, ...]]:
    with gzip.open(path, "rt", encoding="ascii", newline="") as fh:
        text = fh.read()
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if lines == [""]:  # a log without rows is written as a single newline (a trial that never traded)
        lines = []
    if len(lines) != expect_rows:
        raise LogError(f"{path.name}: {len(lines)} rows, the run file says {expect_rows}")
    if hashlib.sha256("\n".join(lines).encode()).hexdigest() != expect_sha:
        raise LogError(f"{path.name}: the rows do not match the sha256 in the run file")
    rows: list[tuple[Any, ...]] = []
    for line in lines:
        cells = line.split(",")
        if len(cells) != len(types):
            raise LogError(f"{path.name}: row with {len(cells)} columns, expected {len(types)}: {line}")
        rows.append(tuple(t(c) for t, c in zip(types, cells, strict=True)))
    return rows


@dataclass(frozen=True)
class LoadedRun:
    meta: dict[str, Any]  # the run's JSON file
    trades: list[Trade]
    reconciliation: Reconciliation
    balance: list[tuple[int, float]]
    day_end_ms: list[int]
    daily_equity: list[float]
    metrics: dict[str, Any]


def load_run(json_path: str | Path, day_end_ms: Sequence[int] | np.ndarray, day_end_bid: Sequence[int] | np.ndarray,
             day_end_ask: Sequence[int] | np.ndarray, contract_size: float | None = None, lot_step: float = 0.01,
             trade_from_ms: int | None = None, check_cost_model: bool = True) -> LoadedRun:
    """Trades, reconciliation, balance, daily equity and metrics of one ``trial_run.py --mode full`` output.

    ``json_path`` is the run's JSON; the three log files next to it are read and checked against the row counts and
    ``sha256_of_rows`` it records. Day-end quotes come from the caller (this module never reads tick data); days
    before ``trade_from_ms`` are dropped. ``contract_size`` defaults to the table of the three registered symbols.
    With ``check_cost_model`` the reconciliation also recomputes swap, commission, swap weight and fixed slip from the
    scenario named in the run file (``cost`` / ``swap`` / ``symbol``; the rollover calendar covers ``first_ms ..
    last_ms``); the ``--gold-heavy`` flag is not recorded in the file, so for XAUUSD only a lower bound on the slip is
    checked. Raises when the run has an error, no log files, or a log that does not pair up.
    """
    path = Path(json_path)
    meta: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if meta.get("error"):
        raise LogError(f"{path.name}: the run failed: {meta['error']}")
    files = meta.get("log_files")
    if not files:
        raise LogError(f"{path.name}: no log_files (was it run with --mode full?)")
    strategy, symbol = str(meta["strategy"]), str(meta["symbol"])
    size = contract_size if contract_size is not None else CONTRACT_SIZE[symbol]
    events = _read_rows(path.parent / files["events"]["file"], files["events"]["rows"], files["events"]["sha256_of_rows"], _event_types(strategy))
    cost_rows = _read_rows(path.parent / files["costs"]["file"], files["costs"]["rows"], files["costs"]["sha256_of_rows"],
                           [int, int, int, int, float, float])
    digits = int(meta["digits"])
    start = float(meta["start_balance"])
    trades = trades_from_log(strategy, events, cost_rows, digits, size, lot_step)
    model: cost_model.Costs | None = None
    if check_cost_model:
        sc = cost_model.scenario(str(meta["cost"]), str(meta["swap"]), symbol)
        times, weights = cost_model.rollovers(int(meta["first_ms"]), int(meta["last_ms"]))
        model = cost_model.Costs(sc, times, weights)
    rec = reconcile(trades, model, lot_step)
    ends = [int(x) for x in day_end_ms]
    keep = [k for k, d in enumerate(ends) if trade_from_ms is None or d >= trade_from_ms]
    ends_k = [ends[k] for k in keep]
    bids_k = [int(day_end_bid[k]) for k in keep]
    asks_k = [int(day_end_ask[k]) for k in keep]
    step_value = size * lot_step / 10**digits
    eq = daily_equity(trades, start, ends_k, bids_k, asks_k, step_value)
    return LoadedRun(meta=meta, trades=trades, reconciliation=rec, balance=balance_curve(trades, start), day_end_ms=ends_k,
                     daily_equity=eq, metrics=metrics(trades, eq, start))
