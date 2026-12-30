"""Portfolio risk limits shared by every research engine (project rules, owner decisions 2026-12-30). Engine-neutral.

One ``RiskGuard`` = one account. Every instrument trades through the SAME guard, so the open-risk, margin, daily-loss and
drawdown rules see the whole portfolio. Calls must be in time order; the guard refuses to go backwards.

Rules, checked in this order (the first failure is the reason of the rejection):

* ``HALTED``: drawdown from the equity peak reached 20 %. Final, no new entry ever again: the strategy has failed.
* ``PAUSED``: drawdown reached 15 %. No new entry for ``pause_ms`` (7 days = 168 h from the moment it was seen). A backtest
  cannot perform the audit the project asks for, so the pause stands in for it: afterwards trading resumes at the reduced
  risk. One pause per episode: the next one needs the drawdown to fall below 15 % and reach it again. (Without a trade the
  equity cannot recover, so "paused until recovered" would be a disguised final stop.)
* ``DAILY_LOSS``: the day's loss reached 5 % (6 % aggressive) of the equity at the start of the day. Latched: a recovery does
  not lift it before the next day. The start of the day is the last equity known before the boundary, so a gap over the
  boundary counts for the new day. The boundary is a parameter: ``utc_day`` or ``ny17_day`` (FX server day).
* size (``try_enter`` only): ``BELOW_MIN_SIZE``, ``ABOVE_MAX_SIZE``, ``LIQ_DISTANCE`` (stop further than half of the way to
  liquidation; only for rules with ``mmr``).
* ``MARGIN``: margin of all open positions + the new one exceeds the equity, or (cross margin, ``margin_stop_out`` > 0) would
  not be covered any more if every stop were hit. So the broker's stop-out can not come before the strategy's own stops,
  gaps excepted. Isolated margin (crypto): ``margin_stop_out=0``.
* ``TRADE_RISK``: loss at the stop above 3 % of the equity (a forced minimum lot can do that).
* ``OPEN_RISK``: loss at the stop of all open positions + the new one above 5 % of the equity.

From 10 % drawdown the requested risk is halved (``risk_scale``). Open positions are never closed by a loss limit; they keep
their stops. ``mark`` returns True when the equity no longer covers the margin: then the ENGINE must close the positions.

Drawdown is tracked from the peak (``dd_peak``) and from the initial deposit (``dd_initial``) separately. The limits act on
``dd_peak``: the peak is never below the deposit, so it is always the stricter of the two.

Mark-to-market: an event-driven engine calls ``mark`` at every bar or tick. An engine that computes a whole trade at once
registers quotes (``attach_quotes``) and reports the exit with ``close_later``; the guard then marks the account itself once a
minute (last quote at or before that minute) while a position is open. Without either, daily loss and drawdown are realised
figures only. ``daily_equity`` holds the last equity of every day seen, ready for ``walk_forward.TrialRun``. Planned risk is the price distance to the stop; costs and
gaps come on top, so a realised loss can exceed 3 %.

``TRADE_RISK`` and ``OPEN_RISK`` can be made flags instead of rejections (``flag_only``) for the report view "all trades,
flagged". That view must never decide about the demo stage. Margin and liquidation can not be relaxed.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from vektorix.backtest.tick_bars import ny_close_server_ms

DAY_MS = 86_400_000
MARK_MS = 60_000
FLAGGABLE = frozenset({"TRADE_RISK", "OPEN_RISK"})
_EPS = 1e-9


def utc_day(ts_ms: int) -> int:
    return ts_ms // DAY_MS


def ny17_day(ts_ms: int) -> int:
    """Day that runs from 17:00 to 17:00 New York (the swap rollover; the project's FX server clock)."""
    return ny_close_server_ms(ts_ms) // DAY_MS


@dataclass(frozen=True)
class RiskLimits:
    trade_risk: float = 0.03
    open_risk: float = 0.05
    daily_loss: float = 0.05  # 0.06 in the aggressive mode, never above
    dd_reduce: float = 0.10
    dd_pause: float = 0.15
    dd_halt: float = 0.20
    reduced_scale: float = 0.5
    pause_ms: int = 7 * DAY_MS
    margin_stop_out: float = 1.0  # close when equity <= this x used margin
    flag_only: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not (0 < self.trade_risk <= 0.03 and 0 < self.open_risk <= 0.05 and 0 < self.daily_loss <= 0.06):
            raise ValueError("limits above the project maximum (trade 3 %, open 5 %, daily 6 %)")
        if not 0 < self.dd_reduce <= self.dd_pause <= self.dd_halt <= 0.20:
            raise ValueError("drawdown steps must be increasing and at most 20 %")
        if not 0 < self.reduced_scale <= 1 or self.pause_ms < 0 or self.margin_stop_out < 0:
            raise ValueError("invalid reduced_scale, pause_ms or margin_stop_out")
        if not self.flag_only <= FLAGGABLE:
            raise ValueError(f"only {sorted(FLAGGABLE)} can be flag-only")


@dataclass(frozen=True)
class LotRules:
    """Contract of one instrument quoted in the account currency. ``mmr`` (maintenance margin rate) turns on the liquidation check."""

    step: float
    min_qty: float
    leverage: float
    contract_size: float = 1.0
    min_notional: float = 0.0
    max_qty: float = math.inf
    mmr: float | None = None

    def floor(self, qty: float) -> float:
        return round(math.floor(qty / self.step + _EPS) * self.step, 10)

    def minimum(self, price: float) -> float:
        by_notional = math.ceil(self.min_notional / (price * self.contract_size) / self.step - _EPS) * self.step
        return round(max(self.min_qty, by_notional), 10)


@dataclass(frozen=True)
class Decision:
    ok: bool
    reason: str  # "" when accepted
    qty: float = 0.0
    risk_usd: float = 0.0
    margin_usd: float = 0.0
    forced_min: bool = False
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Event:
    ts_ms: int
    kind: str  # ENTRY | REJECT | CLOSE | STATE
    reason: str
    position_id: str
    equity: float
    risk_usd: float = 0.0


@dataclass
class _Open:
    risk_usd: float
    margin_usd: float
    symbol: str = ""  # set with the exit report: enough to value the position on the attached quotes
    side: int = 0
    entry_px: float = 0.0
    usd_per_px: float = 0.0


class RiskGuard:
    def __init__(self, start_equity: float, limits: RiskLimits | None = None, *, day_of: Callable[[int], int] = utc_day) -> None:
        if not (math.isfinite(start_equity) and start_equity > 0):
            raise ValueError("start_equity must be positive and finite")
        self.limits = RiskLimits() if limits is None else limits
        self.start_equity = self.balance = self.equity = self.peak = self.low = float(start_equity)
        self.max_dd_peak = self.max_dd_initial = 0.0
        self.halted = False
        self.positions: dict[str, _Open] = {}
        self.journal: list[Event] = []
        self.daily_equity: list[tuple[int, float]] = []
        self._quotes: dict[str, tuple[NDArray[Any], NDArray[Any], NDArray[Any]]] = {}
        self._day_of = day_of
        self._now: int | None = None
        self._day: int | None = None
        self._day_start = self.equity
        self._day_blocked = False
        self._reduced = False
        self._pause_armed = True
        self._paused_until: int | None = None
        self._pending: list[tuple[int, int, str, float]] = []
        self._seq = 0

    # ---- state -----------------------------------------------------------------------------------------------------

    @property
    def dd_peak(self) -> float:
        return max(0.0, 1.0 - self.equity / self.peak)

    @property
    def dd_initial(self) -> float:
        return max(0.0, 1.0 - self.equity / self.start_equity)

    @property
    def open_risk_usd(self) -> float:
        return math.fsum(p.risk_usd for p in self.positions.values())

    @property
    def used_margin_usd(self) -> float:
        return math.fsum(p.margin_usd for p in self.positions.values())

    def _log(self, ts: int, kind: str, reason: str, pid: str = "", risk: float = 0.0) -> None:
        self.journal.append(Event(ts, kind, reason, pid, self.equity, risk))

    def _step(self, ts: int, equity: float) -> None:
        """One instant: day change first (with the equity known before it), then the limits on the new equity."""
        if self._now is not None and ts < self._now:
            raise ValueError(f"time goes backwards: {ts} after {self._now}")
        if not math.isfinite(equity):
            raise ValueError("equity must be finite")
        last, self._now = self._now, ts
        day = self._day_of(ts)
        if day != self._day:
            if self._day is not None and last is not None:
                self.daily_equity.append((last, self.equity))
            self._day, self._day_start, self._day_blocked = day, self.equity, False
        self.equity = equity
        self.peak, self.low = max(self.peak, equity), min(self.low, equity)
        self.max_dd_peak = max(self.max_dd_peak, self.dd_peak)
        self.max_dd_initial = max(self.max_dd_initial, self.dd_initial)
        lim, dd = self.limits, self.dd_peak + 1e-12
        if not self._day_blocked and self._day_start - equity >= lim.daily_loss * self._day_start - _EPS:
            self._day_blocked = True
            self._log(ts, "STATE", "DAILY_LOSS")
        if (dd >= lim.dd_reduce) != self._reduced:
            self._reduced = not self._reduced
            self._log(ts, "STATE", "DD_REDUCE" if self._reduced else "DD_NORMAL")
        if dd < lim.dd_pause:
            self._pause_armed = True
        elif self._pause_armed:
            self._pause_armed, self._paused_until = False, ts + lim.pause_ms
            self._log(ts, "STATE", "DD_PAUSE")
        if not self.halted and dd >= lim.dd_halt:
            self.halted = True
            self._log(ts, "STATE", "DD_HALT")

    def _floating(self, grid: NDArray[np.int64]) -> NDArray[np.float64]:
        """Open result at each instant of ``grid``: a long is valued at the bid, a short at the ask."""
        total = np.zeros(len(grid))
        for p in self.positions.values():
            if p.side and p.symbol in self._quotes:
                ts, bid, ask = self._quotes[p.symbol]
                at = np.searchsorted(ts, grid, side="right") - 1
                px = (bid if p.side > 0 else ask)[np.maximum(at, 0)]
                total += np.where(at >= 0, p.side * (px - p.entry_px) * p.usd_per_px, 0.0)
        return total

    def _walk(self, until: int, include: bool) -> None:
        """Mark the account every minute after the current time and before ``until`` (at ``until`` too with ``include``)."""
        if self._now is None or until <= self._now or not any(p.side for p in self.positions.values()):
            return
        first = (self._now // MARK_MS + 1) * MARK_MS
        grid = np.arange(first, until, MARK_MS, dtype=np.int64)
        if include:
            grid = np.append(grid, until)
        for t, x in zip(grid.tolist(), self._floating(grid).tolist(), strict=True):
            self._step(t, self.balance + x)

    def _advance(self, ts: int) -> None:
        """Book the scheduled exits that are due, in time order, then move the clock to ``ts``."""
        if self._now is not None and ts < self._now:
            raise ValueError(f"time goes backwards: {ts} after {self._now}")
        while self._pending and self._pending[0][0] <= ts:
            t = self._pending[0][0]
            self._walk(t, include=False)
            _, _, pid, pnl = heapq.heappop(self._pending)
            self._close(t, pid, self.balance + pnl, None)
        self._walk(ts, include=True)
        self._step(ts, self.equity)

    def _close(self, ts: int, pid: str, balance: float, equity: float | None) -> None:
        if pid not in self.positions:
            raise KeyError(pid)
        del self.positions[pid]
        self.balance = balance
        self._step(ts, balance + float(self._floating(np.array([ts], dtype=np.int64))[0]) if equity is None else equity)
        self._log(ts, "CLOSE", "", pid)

    # ---- what the engine reports -----------------------------------------------------------------------------------

    def mark(self, ts_ms: int, equity: float) -> bool:
        """Mark-to-market equity of the whole account. True = margin no longer covered: close the positions now."""
        self._advance(ts_ms)
        self._step(ts_ms, equity)
        used = self.used_margin_usd
        breach = used > 0 and equity <= self.limits.margin_stop_out * used
        if breach:
            self._log(ts_ms, "STATE", "MARGIN_STOP_OUT")
        return breach

    def close(self, ts_ms: int, position_id: str, balance: float, equity: float | None = None) -> None:
        """A position closed: the realised balance after it; ``equity`` when other positions carry a floating result."""
        self._advance(ts_ms)
        self._close(ts_ms, position_id, balance, equity)

    def attach_quotes(self, symbol: str, ts_ms: NDArray[Any], bid: NDArray[Any], ask: NDArray[Any]) -> None:
        """Quotes for marking. ``ts_ms`` = when the quote became KNOWN: the tick time, or the CLOSE time of a bar."""
        if not len(ts_ms) == len(bid) == len(ask):
            raise ValueError("ts_ms, bid and ask differ in length")
        self._quotes[symbol] = (ts_ms, bid, ask)

    def close_later(self, ts_ms: int, position_id: str, pnl_usd: float, *, symbol: str = "", side: int = 0, entry_px: float = 0.0,
                    usd_per_px: float = 0.0) -> None:
        """For engines that compute a whole trade at once: the exit is booked when the clock reaches ``ts_ms``, not before,
        so its result cannot influence an earlier decision. ``ts_ms`` = the moment the result is known (the bar's CLOSE).
        With ``symbol``, ``side`` (+1 / -1), ``entry_px`` and ``usd_per_px`` the position is marked on the attached quotes."""
        if position_id not in self.positions:
            raise KeyError(position_id)
        if (self._now is not None and ts_ms < self._now) or not math.isfinite(pnl_usd):
            raise ValueError("exit before the current time or result not finite")
        if any(p[2] == position_id for p in self._pending):
            raise ValueError(f"exit of {position_id!r} is already scheduled")
        if side and symbol not in self._quotes:
            raise ValueError(f"no quotes attached for {symbol!r}")
        p = self.positions[position_id]
        p.symbol, p.side, p.entry_px, p.usd_per_px = symbol, side, entry_px, usd_per_px
        self._seq += 1
        heapq.heappush(self._pending, (ts_ms, self._seq, position_id, pnl_usd))

    def track(self, position_id: str, symbol: str, side: int, entry_px: float, usd_per_px: float) -> None:
        """Mark an admitted position on the attached quotes while its exit is not known yet (report it with ``close``)."""
        if symbol not in self._quotes:
            raise ValueError(f"no quotes attached for {symbol!r}")
        p = self.positions[position_id]
        p.symbol, p.side, p.entry_px, p.usd_per_px = symbol, side, entry_px, usd_per_px

    def finish(self) -> None:
        """Book every exit still scheduled and the last day (end of the run)."""
        if self._pending:
            self._advance(max(p[0] for p in self._pending))
        if self._now is not None and (not self.daily_equity or self.daily_equity[-1][0] != self._now):
            self.daily_equity.append((self._now, self.equity))

    def set_risk(self, position_id: str, risk_usd: float) -> None:
        """New loss at the stop after the stop was moved."""
        if not (math.isfinite(risk_usd) and risk_usd >= 0):
            raise ValueError("risk_usd must be >= 0 and finite")
        self.positions[position_id].risk_usd = risk_usd

    # ---- decisions ---------------------------------------------------------------------------------------------------

    def risk_scale(self, ts_ms: int) -> float:
        """Factor for the per-trade risk BEFORE sizing: 1, or ``reduced_scale`` from 10 % drawdown."""
        self._advance(ts_ms)
        return self.limits.reduced_scale if self._reduced else 1.0

    def _state_block(self, ts: int) -> str:
        if self.halted:
            return "HALTED"
        if self._paused_until is not None and ts < self._paused_until:
            return "PAUSED"
        return "DAILY_LOSS" if self._day_blocked else ""

    def admit(self, ts_ms: int, position_id: str, risk_usd: float, margin_usd: float = 0.0) -> Decision:
        """Accept or reject an order the engine has already sized; an accepted one is registered as open."""
        self._advance(ts_ms)
        return self._admit(ts_ms, position_id, Decision(True, "", risk_usd=risk_usd, margin_usd=margin_usd))

    def _admit(self, ts: int, pid: str, want: Decision) -> Decision:
        if pid in self.positions:
            raise ValueError(f"position {pid!r} is already open")
        if not (math.isfinite(want.risk_usd) and want.risk_usd >= 0 and math.isfinite(want.margin_usd) and want.margin_usd >= 0):
            raise ValueError("risk and margin must be >= 0 and finite")
        lim, eq = self.limits, self.equity
        reason = self._state_block(ts) or want.reason
        flags: list[str] = []
        margin = self.used_margin_usd + want.margin_usd
        after_stops = eq - self.open_risk_usd - want.risk_usd
        if not reason and margin > 0 and (margin > eq + _EPS or lim.margin_stop_out * margin > after_stops + _EPS):
            reason = "MARGIN"
        for name, risk, cap in (("TRADE_RISK", want.risk_usd, lim.trade_risk),
                                ("OPEN_RISK", self.open_risk_usd + want.risk_usd, lim.open_risk)):
            if not reason and risk > cap * eq + _EPS:
                if name in lim.flag_only:
                    flags.append(name)
                else:
                    reason = name
        if reason:
            self._log(ts, "REJECT", reason, pid, want.risk_usd)
            return replace(want, ok=False, reason=reason, qty=0.0)
        self.positions[pid] = _Open(want.risk_usd, want.margin_usd)
        self._log(ts, "ENTRY", "|".join(flags), pid, want.risk_usd)
        return replace(want, flags=tuple(flags))

    def try_enter(self, ts_ms: int, position_id: str, *, entry: float, stop: float, risk: float, rules: LotRules,
                  force_min: bool = False) -> Decision:
        """Size ``capital x risk x scale / stop distance`` down to the lot step, then apply every limit.

        ``capital`` = the realised balance, or the marked equity when an open loss makes that one smaller.

        ``force_min``: take the exchange minimum when the size falls below it (both 2026-12-30 specifications do; the
        3 % cap then still rejects what the account cannot carry), else ``BELOW_MIN_SIZE``.
        """
        dist = abs(entry - stop)
        if not (math.isfinite(entry) and math.isfinite(stop) and entry > 0 and dist > 0):
            raise ValueError("entry must be positive and the stop away from it")
        if not 0 < risk <= self.limits.trade_risk:
            raise ValueError(f"risk must be in (0, {self.limits.trade_risk}]")
        scale = self.risk_scale(ts_ms)
        qty = rules.floor(max(min(self.balance, self.equity), 0.0) * risk * scale / (dist * rules.contract_size))
        low, reason, forced = rules.minimum(entry), "", False
        if qty < low - 1e-12:
            forced = force_min
            qty, reason = low, "" if force_min else "BELOW_MIN_SIZE"
        if qty > rules.max_qty:
            reason = "ABOVE_MAX_SIZE"
        if not reason and rules.mmr is not None and dist / entry > 0.5 * max(1 / rules.leverage - rules.mmr, 0.0) + 1e-12:
            reason = "LIQ_DISTANCE"
        units = qty * rules.contract_size
        return self._admit(ts_ms, position_id, Decision(True, reason, qty, units * dist, units * entry / rules.leverage, forced))


# ---------------------------------------------------------------------------------------------------------------------
# adapters to the ``RiskGate`` protocols of the two replays


class F6Gate:
    """``f6_replay.RiskGate`` over all instruments of ``run_portfolio``: ``gate.attach(replayers)``, run, ``gate.finish()``.

    ``f6_replay`` finishes a trade inside ``step``; the gate picks it up from ``Replayer.log`` before the next decision and hands
    it to the guard, which marks it minute by minute and books the exit at its own time. Two things the protocol of ``allow``
    does not carry yet: the margin (optional ``margin_usd``; without it only the replay's own per-trade check applies), and
    the halved risk, because the size is fixed before the question. Multiply ``spec.risk`` by ``risk_scale(ts)`` before sizing;
    if that call is missing while the risk must be halved, ``allow`` rejects with ``DD_REDUCE_NOT_APPLIED``.
    """

    def __init__(self, guard: RiskGuard) -> None:
        self.guard = guard
        self._legs: dict[str, Any] = {}
        self._waiting: set[str] = set()
        self._scaled_at: tuple[int, str] | None = None

    def attach(self, replayers: Iterable[Any]) -> None:
        for r in replayers:
            self._legs[r.symbol] = r
            self.guard.attach_quotes(r.symbol, r.ts, r.bid, r.ask)

    def _sync(self) -> None:
        for symbol in sorted(self._waiting):
            r = self._legs[symbol]
            t = r.log.trades[-1]
            self.guard.close_later(t.exit_ms, symbol, t.net_usd, symbol=symbol, side=t.side, entry_px=t.entry_booked,
                                   usd_per_px=t.steps * r.step_value)
        self._waiting.clear()

    def risk_scale(self, ts_ms: int, symbol: str) -> float:
        self._sync()
        self._scaled_at = (ts_ms, symbol)
        return self.guard.risk_scale(ts_ms)

    def allow(self, ts_ms: int, planned_risk_usd: float, side: str, symbol: str, account: Any, margin_usd: float = 0.0) -> str | None:
        if symbol not in self._legs:
            raise ValueError(f"attach the replayer of {symbol!r} first")
        self._sync()
        g = self.guard
        scale = g.risk_scale(ts_ms)
        if abs(account.balance_at(ts_ms) - g.balance) > 1e-6:
            raise ValueError(f"replay balance {account.balance_at(ts_ms)} differs from the guard's {g.balance}")
        if scale < 1.0 and self._scaled_at != (ts_ms, symbol) and not g._state_block(ts_ms):
            g._log(ts_ms, "REJECT", "DD_REDUCE_NOT_APPLIED", symbol, planned_risk_usd)
            return "SKIPPED_RISK:DD_REDUCE_NOT_APPLIED"
        d = g.admit(ts_ms, symbol, planned_risk_usd, margin_usd)
        if not d.ok:
            return f"SKIPPED_RISK:{d.reason}"
        self._waiting.add(symbol)
        return None

    def finish(self) -> None:
        self._sync()
        self.guard.finish()


class CryptoGate:
    """``crypto_sim.RiskGate``: ``approve`` returns ``(qty, reason)``; the reason is ``OK``, ``OK:<flags>`` or the rejection.

    ``crypto_sim.simulate_trade`` returns the finished trade at once: report it with ``exited`` (the CLOSE time of the exit bar
    and the net result). Call ``approve`` for all symbols in time order, ``guard.finish()`` at the end. For marking attach
    ``guard.attach_quotes(symbol, bar_open_ms + 60_000, close, close)``. The margin is isolated: build the guard with
    ``RiskLimits(margin_stop_out=0)``.
    """

    def __init__(self, guard: RiskGuard, rules: Mapping[str, LotRules], risk: float = 0.02, *, force_min: bool = True) -> None:
        self.guard, self.rules, self.risk, self.force_min = guard, dict(rules), risk, force_min
        self._open: dict[str, tuple[int, float, float]] = {}

    def approve(self, symbol: str, ts_ms: int, side: int, price: float, stop_frac: float) -> tuple[float, str]:
        rules = self.rules[symbol]
        d = self.guard.try_enter(ts_ms, symbol, entry=price, stop=price * (1 - side * stop_frac), risk=self.risk, rules=rules,
                                 force_min=self.force_min)
        if not d.ok:
            return 0.0, d.reason
        self._open[symbol] = (side, price, d.qty * rules.contract_size)
        return d.qty, ":".join(("OK", *d.flags))

    def exited(self, symbol: str, ts_ms: int, pnl_usd: float) -> None:
        side, price, units = self._open[symbol]
        if symbol in self.guard._quotes:
            self.guard.close_later(ts_ms, symbol, pnl_usd, symbol=symbol, side=side, entry_px=price, usd_per_px=units)
        else:
            self.guard.close_later(ts_ms, symbol, pnl_usd)
        del self._open[symbol]
