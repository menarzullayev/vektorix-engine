"""F6 tick replay: executes the trade plans of ``f6_signals`` on bid/ask ticks (prereg-v4 F6 spec section 3). PARITY/RESEARCH TOOL.

Conventions inherited from ``f1_reference`` (same ``Spec``, integer points, ``costs.exec_price`` booking, skip order, L3 cost
test) and not repeated: entry on the FIRST tick of the entry bar (long at the ask, short at the bid, market order); the stop
is a market-on-touch order on the opposite quote and is checked FIRST on a tick where both stop and target are reached (SS-11);
a tick that jumps past the stop fills at THAT tick's quote, i.e. the next available price after a gap, never at the stop level.
The target (variant ``tp1R``) is a limit order filled at its level with no slippage (D-106).

Exits: ``SL``, ``TP``, ``TIME_EXIT`` (first tick at or after the entry bar's open + ``TIME_EXIT_BARS`` x H4), ``END_OF_FOLD``
(first tick at or after ``window_end_ms``: quoted bid/ask with execution cost, owner rule 2026-12-30) and ``END_OF_TEST`` (data ends).

One position at a time (``SKIPPED_OPEN_POSITION``). Size: ``floor(risk x balance / (D x step_value))`` lots; below the minimum lot
the minimum is TAKEN and flagged in the trade row (``min_lot`` True); the $50 / $100 views are made from the trade rows by
``f6_sizing``, not by re-running. Risk-limit hook: ``risk`` (optional) is the junction for the shared risk module (daily loss,
drawdown, open risk); with ``None`` nothing beyond the sizing rule is enforced.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.f1_reference import Spec
from vektorix.backtest.f2_reference import _first_beyond, round_half_up
from vektorix.backtest.f6_signals import H4_MS, TIME_EXIT_BARS, VARIANTS, Plan, target_price

WINDOW_FIRST_MS = 1_475_280_000_000  # 2016-10-01 UTC: nothing earlier is read
WINDOW_LAST_MS = 1_793_491_200_000  # 2026-11-01 UTC (exclusive): nothing later is read
SKIP_REASONS = (
    "OUT_OF_WINDOW",
    "SKIPPED_OPEN_POSITION",
    "LAST_TICK",
    "SKIPPED_BLOCKED:gap",
    "SKIPPED_BLOCKED:P1",
    "SKIPPED_BLOCKED:P2",
    "SKIPPED_BLOCKED:P3",
    "SKIPPED_COST",
    "SKIPPED_BEYOND_LEVEL",
    "SKIPPED_SIZE",
    "SKIPPED_MARGIN",
    "SKIPPED_RISK",
    "SKIPPED_MINLOT_OVER_CAP",
)


class Account:
    """One account shared by every instrument of a portfolio run. Realised results only, in time order.

    A trade is *known* to the account from its entry (its planned risk is open until its exit time); its P/L counts only for
    queries at or after its exit time, so a decision at time ``t`` never sees a result that is still in the future.
    """

    def __init__(self, start_balance: float) -> None:
        self.start_balance = start_balance
        self._trades: list[
            tuple[int, int, float, float, str]
        ] = []  # (entry_ms, exit_ms, net_usd, planned_risk_usd, symbol)

    def add(
        self, entry_ms: int, exit_ms: int, net_usd: float, planned_risk_usd: float, symbol: str
    ) -> None:
        self._trades.append((entry_ms, exit_ms, net_usd, planned_risk_usd, symbol))

    def balance_at(self, t_ms: int) -> float:
        return self.start_balance + sum(n for _, x, n, _, _ in self._trades if x <= t_ms)

    def peak_balance_at(self, t_ms: int) -> float:
        """Highest realised balance up to ``t_ms`` (closed-trade peak; a mark-to-market peak is stricter and is a stage-2 option)."""
        bal, peak = self.start_balance, self.start_balance
        for _, _x, n, _, _ in sorted((t for t in self._trades if t[1] <= t_ms), key=lambda t: t[1]):
            bal += n
            peak = max(peak, bal)
        return peak

    def realised_between(self, a_ms: int, b_ms: int) -> float:
        """Net P/L of trades closed in ``(a_ms, b_ms]`` (the daily-loss window is chosen by the risk module)."""
        return sum(n for _, x, n, _, _ in self._trades if a_ms < x <= b_ms)

    def open_risk_at(self, t_ms: int) -> float:
        """Sum of planned stop losses of trades entered at or before ``t_ms`` and not yet exited."""
        return sum(r for e, x, _, r, _ in self._trades if e <= t_ms < x)


class RiskGate(Protocol):
    """Junction for the shared risk module; it sees every instrument of the account in time order.

    ``allow`` returns a skip reason (``SKIPPED_RISK:...``) or ``None``; ``account`` answers balance, peak, open risk and realised
    P/L at the decision time; ``margin_usd`` is the margin of the planned position. A gate may also define
    ``risk_scale(ts_ms, symbol) -> float``: the replay calls it BEFORE sizing and multiplies ``spec.risk`` by the result (the
    halved risk from 10 % drawdown). There is no ``closed`` callback: closes are read from the account or the gate's own sync.
    """

    def allow(
        self,
        ts_ms: int,
        planned_risk_usd: float,
        side: str,
        symbol: str,
        account: Account,
        margin_usd: float = 0.0,
    ) -> str | None: ...


@dataclass(frozen=True)
class Trade:
    plan_signal_bar: int
    entry_tick: int
    exit_tick: int
    entry_ms: int
    exit_ms: int
    side: int
    entry_px: int
    exit_px: int
    entry_booked: int
    exit_booked: int
    stop_px: int
    dist: int  # |fill - stop| in points
    steps: int
    min_lot: bool
    exit_reason: str
    swap_usd: float
    commission_usd: float
    gross_usd: float
    net_usd: float
    initial_risk_usd: float
    spread_entry: int


@dataclass
class Log:
    trades: list[Trade] = field(default_factory=list)
    skips: list[tuple[int, int, str]] = field(
        default_factory=list
    )  # (signal_bar, ts_ms or -1, reason)


def window_ok(first_ms: int, last_ms: int) -> bool:
    """The only data F6 may read: 2016-10 .. 2026-10 inclusive."""
    return first_ms >= WINDOW_FIRST_MS and last_ms < WINDOW_LAST_MS


class Replayer:
    """Replay of one instrument; ``step`` executes one plan against the (possibly shared) account."""

    def __init__(
        self,
        symbol: str,
        ts_ms: NDArray[np.int64],
        bid: NDArray[np.int64],
        ask: NDArray[np.int64],
        bar_open_ms: NDArray[np.int64],
        spec: Spec,
        variant: str,
        *,
        window_start_ms: int | None = None,
        window_end_ms: int | None = None,
        entry_end_ms: int | None = None,
        in_gap: Callable[[int, int], bool] | None = None,
        costs: Costs | None = None,
        blocked: NDArray[np.int8] | None = None,
        risk: RiskGate | None = None,
        account: Account | None = None,
        minlot_loss_cap: float | None = None,
    ) -> None:
        n = len(ts_ms)
        if n == 0:
            raise ValueError("f6_replay: no ticks")
        if len(bid) != n or len(ask) != n:
            raise ValueError("f6_replay: ts_ms, bid and ask differ in length")
        if variant not in VARIANTS:
            raise ValueError(f"unknown variant {variant!r}")
        if not window_ok(int(ts_ms[0]), int(ts_ms[-1])):
            raise PermissionError("f6_replay: ticks outside 2016-10 .. 2026-10 are refused")
        self.symbol, self.ts, self.bid, self.ask, self.bars = symbol, ts_ms, bid, ask, bar_open_ms
        self.spec, self.variant, self.in_gap, self.blocked, self.risk = (
            spec,
            variant,
            in_gap,
            blocked,
            risk,
        )
        self.cst = ZERO if costs is None else costs
        self.w_start = window_start_ms
        self.n, self.last = n, n - 1
        self.scale = 10**spec.digits
        self.step_value = spec.contract_size * spec.lot_step / self.scale
        self.min_steps = round_half_up(spec.lot_min / spec.lot_step)
        self.max_steps = round_half_up(spec.lot_max / spec.lot_step)
        self.xe_entry = (
            n if entry_end_ms is None else int(np.searchsorted(ts_ms, entry_end_ms, side="left"))
        )  # entries only before this; exits are not cut (continuous run, chunked ticks)
        self.xe = (
            n if window_end_ms is None else int(np.searchsorted(ts_ms, window_end_ms, side="left"))
        )
        self.minlot_cap = minlot_loss_cap  # view (b): a minimum-lot trade losing more than this share of equity is skipped
        self.account = Account(spec.start_balance) if account is None else account
        self.busy_until = -1
        self.log = Log()

    def entry_ms(self, p: Plan) -> int:
        """Timestamp of the entry tick of a plan (used to order plans of several instruments in time)."""
        e = int(np.searchsorted(self.ts, int(self.bars[p.entry_bar]), side="left"))
        return int(self.ts[min(e, self.last)])

    def step(self, p: Plan) -> None:
        ts_ms, bid, ask, spec, cst, last = (
            self.ts,
            self.bid,
            self.ask,
            self.spec,
            self.cst,
            self.last,
        )
        e = int(np.searchsorted(ts_ms, int(self.bars[p.entry_bar]), side="left"))
        if e >= self.n:
            self.log.skips.append((p.signal_bar, -1, "LAST_TICK"))
            return
        t_e = int(ts_ms[e])
        long = p.side > 0
        sd = "L" if long else "S"
        if (self.w_start is not None and t_e < self.w_start) or e >= min(self.xe, self.xe_entry):
            self.log.skips.append((p.signal_bar, t_e, "OUT_OF_WINDOW"))
            return
        if t_e <= self.busy_until:
            self.log.skips.append((p.signal_bar, t_e, "SKIPPED_OPEN_POSITION"))
            return
        eb, ea = int(bid[e]), int(ask[e])
        fill = ea if long else eb
        stop = p.stop
        dist = fill - stop if long else stop - fill
        skip = ""
        if e >= last:
            skip = "LAST_TICK"
        elif self.in_gap is not None and self.in_gap(
            int(self.bars[p.signal_bar]) - spec.late_ms - 1, t_e
        ):
            skip = "SKIPPED_BLOCKED:gap"
        elif self.blocked is not None and int(self.blocked[e]) != 0:
            skip = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(self.blocked[e])]
        elif dist < spec.cost_mult * spec.s_med:
            skip = "SKIPPED_COST"
        elif dist <= 0 or ((eb <= stop) if long else (ea >= stop)):
            skip = "SKIPPED_BEYOND_LEVEL"
        steps, min_lot, margin = 0, False, 0.0
        balance = self.account.balance_at(t_e)
        if not skip:
            scaler = getattr(
                self.risk, "risk_scale", None
            )  # optional method of the gate: halved risk from 10 % drawdown
            scale = float(scaler(t_e, self.symbol)) if scaler is not None else 1.0
            steps = min(
                math.floor(spec.risk * scale * balance / (dist * self.step_value) + 1e-9),
                self.max_steps,
            )
            if steps < self.min_steps:
                steps, min_lot = (
                    self.min_steps,
                    True,
                )  # taken and flagged, not dropped (owner decision 2026-12-30)
            if (
                min_lot
                and self.minlot_cap is not None
                and steps * dist * self.step_value > self.minlot_cap * balance
            ):
                skip = "SKIPPED_MINLOT_OVER_CAP"
            margin = steps * spec.lot_step * spec.contract_size * fill / self.scale / spec.leverage
            if not skip and margin > balance:
                skip = "SKIPPED_MARGIN"
        planned = dist * steps * self.step_value
        if not skip and self.risk is not None:
            skip = self.risk.allow(t_e, planned, sd, self.symbol, self.account, margin) or ""
        if skip:
            self.log.skips.append((p.signal_bar, t_e, skip))
            return
        entry_booked = cst.exec_price(fill, long, ea - eb)
        px = bid if long else ask
        x = int(
            np.searchsorted(
                ts_ms, int(self.bars[p.entry_bar]) + TIME_EXIT_BARS * H4_MS, side="left"
            )
        )
        scan_end = min(x, self.xe, last)
        target = target_price(fill, stop, p.side, self.variant)
        j_sl = _first_beyond(px, e + 1, scan_end, stop, below=long)
        j_tp = -1 if target is None else _first_beyond(px, e + 1, scan_end, target, below=not long)
        if j_sl >= 0 and (j_tp < 0 or j_sl <= j_tp):
            j, reason = j_sl, "SL"
        elif j_tp >= 0:
            j, reason = j_tp, "TP"
        elif x <= last and x <= self.xe:
            j, reason = x, "TIME_EXIT"
        elif self.xe <= last and self.xe < x:
            j, reason = self.xe, "END_OF_FOLD"
        else:
            j, reason = last, "END_OF_TEST"
        exit_price = target if reason == "TP" and target is not None else int(px[j])
        exit_booked = (
            exit_price
            if reason == "TP"
            else cst.exec_price(exit_price, not long, int(ask[j]) - int(bid[j]))
        )
        sign = 1 if long else -1
        _, swap = cst.swap_for(sign, t_e, int(ts_ms[j]), steps, self.step_value, fill)
        commission = cst.commission_usd(steps, spec.lot_step)
        gross = sign * (exit_price - fill) * steps * self.step_value
        net = sign * (exit_booked - entry_booked) * steps * self.step_value + swap - commission
        self.busy_until = int(ts_ms[j])
        self.account.add(t_e, self.busy_until, net, planned, self.symbol)
        self.log.trades.append(
            Trade(
                p.signal_bar,
                e,
                j,
                t_e,
                self.busy_until,
                sign,
                fill,
                exit_price,
                entry_booked,
                exit_booked,
                stop,
                dist,
                steps,
                min_lot,
                reason,
                swap,
                commission,
                gross,
                net,
                planned,
                ea - eb,
            )
        )


def run(
    ts_ms: NDArray[np.int64],
    bid: NDArray[np.int64],
    ask: NDArray[np.int64],
    bar_open_ms: NDArray[np.int64],
    plans: Sequence[Plan],
    spec: Spec,
    variant: str,
    *,
    symbol: str = "",
    **kw: Any,
) -> Log:
    """One instrument on its own account. ``kw``: ``window_start_ms``, ``window_end_ms``, ``in_gap``, ``costs``, ``blocked``, ``risk``."""
    r = Replayer(symbol, ts_ms, bid, ask, bar_open_ms, spec, variant, **kw)
    for p in plans:
        r.step(p)
    return r.log


def run_portfolio(legs: dict[str, tuple[Replayer, Sequence[Plan]]]) -> dict[str, Log]:
    """Three instruments, ONE account: plans of all legs are executed in entry-time order (ties: symbol name), so the risk gate and
    the balance used for sizing see the same shared history. Every ``Replayer`` must have been built with the same ``Account``."""
    accounts = {id(r.account) for r, _ in legs.values()}
    if len(accounts) != 1:
        raise ValueError("run_portfolio: all legs must share one Account")
    todo = sorted(
        ((r.entry_ms(p), sym, i) for sym, (r, plans) in legs.items() for i, p in enumerate(plans))
    )
    for _, sym, i in todo:
        r, plans = legs[sym]
        r.step(plans[i])
    return {sym: r.log for sym, (r, _) in legs.items()}


def drawdowns(
    items: Sequence[tuple[Trade, NDArray[np.int64], NDArray[np.int64], NDArray[np.int64], float]],
    start_balance: float,
) -> dict[str, float]:
    """Max drawdown (share of the running peak) of a set of trades, closed-trade and mark-to-market side by side.

    ``items``: ``(trade, ts_ms, bid, ask, step_value)`` of each trade (several instruments allowed: one account). Mark-to-market
    equity = realised balance + floating P/L of every open trade at the exit-side quote (long: bid, short: ask) booked from the
    cost-adjusted entry; sampled on every tick of every open trade. Floating swap is not accrued (booked at exit only).
    """
    if not items:
        return {"dd_closed": 0.0, "dd_mtm": 0.0, "min_equity_mtm": start_balance}
    done = sorted(items, key=lambda it: it[0].exit_ms)
    exit_ms = np.array([it[0].exit_ms for it in done], dtype=np.int64)
    cum = start_balance + np.cumsum([it[0].net_usd for it in done])
    closed = np.concatenate(([start_balance], cum))
    dd_closed = float(
        np.max((np.maximum.accumulate(closed) - closed) / np.maximum.accumulate(closed))
    )
    grid = np.unique(np.concatenate([it[1][it[0].entry_tick : it[0].exit_tick + 1] for it in done]))
    realised = closed[np.searchsorted(exit_ms, grid, side="right")]
    equity = realised.copy()
    for tr, ts, bid, ask, step_value in done:
        live = (grid >= tr.entry_ms) & (grid < tr.exit_ms)
        if not live.any():
            continue
        seg = slice(tr.entry_tick, tr.exit_tick + 1)
        pos = np.searchsorted(ts[seg], grid[live], side="right") - 1
        px = (bid if tr.side > 0 else ask)[seg][pos]
        equity[live] += tr.side * (px - tr.entry_booked) * tr.steps * step_value
    full = np.concatenate(([start_balance], equity))
    peak = np.maximum.accumulate(full)
    return {
        "dd_closed": dd_closed,
        "dd_mtm": float(np.max((peak - full) / peak)),
        "min_equity_mtm": float(full.min()),
    }
