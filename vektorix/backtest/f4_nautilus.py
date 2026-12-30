"""F4 (in-week trend, Friday close) as a NautilusTrader strategy: the second implementation of the F4 parity contract.

PARITY TOOL, NOT A BACKTEST. Same contract as ``f4_reference.run``. Orders and fill bookkeeping are those of
``f1_nautilus.F1Strategy`` (market entry, server stop, market exits; no target). The strategy builds the D1 bars, the
fixed-point Wilder ATR, the signal and every skip decision from the ticks it is handed one at a time.

Streaming order on a tick ``t``: (1) when a position is open, the bars whose close lies before ``t`` are closed first
(they can only schedule an opposite-signal exit, never an entry), then the exits are decided in the reference's order:
a stop the engine filled before the callback, the opposite-signal exit on the first tick at or after its ``reopen``,
the weekly time exit, the end of the data; (2) when flat, the bars are closed and a pending entry is taken on the first
tick at or after its ``reopen``; (3) the tick is added to the bar it belongs to.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

import numpy as np
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.objects import Quantity

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.f1_nautilus import F1Strategy, Tick
from vektorix.backtest.f2_nautilus import build_engine
from vektorix.backtest.f4_reference import (
    ATR_DAYS,
    FP,
    Log,
    Spec,
    Variant,
    holiday_week,
    reopen_ms,
    week_exits,
)
from vektorix.backtest.nautilus_feed import DEFAULT_CHUNK_TICKS, run_chunked
from vektorix.backtest.turtle_nautilus import QUOTE_SIZE, EngineRejection

__all__ = ["F4Strategy", "run"]


class F4Strategy(F1Strategy):
    def __init__(self, inst: Any, spec: Spec, variant: Variant, windows: Sequence[Sequence[int | str]], n_ticks: int,
                 trade_from: int, in_gap: Callable[[int, int], bool] | None, costs: Costs, blocked: np.ndarray | None,
                 signal_bid: np.ndarray | None) -> None:
        self.symbol = getattr(spec, "symbol", None)
        self._weeks = week_exits(windows, getattr(spec, "symbol"))  # noqa: B009
        self._closes: list[int] = []
        self._trs: list[int] = []
        self._atr = -1
        self._pend_entry: tuple[int, int, str, int] | None = None  # reopen, r, day_key, close
        self._pend_exit: int | None = None  # reopen of the opposite-signal exit
        self._prev_ts: int | None = None
        self._exit_reopen: int | None = None
        self._eot_wait = False
        self._rlast = 0
        super().__init__(inst, spec, variant, windows, n_ticks, trade_from, in_gap, costs, blocked, signal_bid, "F4-001")  # type: ignore[arg-type]
        self.result = Log()

    @staticmethod
    def _parse_days(windows: Sequence[Sequence[int | str]]) -> list[tuple[str, int, int, int, int, int]]:
        days, prev = [], -(2**62)
        for r in windows:
            key, roll = str(r[0]), int(r[5])
            if not prev < roll:
                raise ValueError(f"day table row {key}: rollovers must increase")
            prev = roll
            days.append((key, 0, 0, 0, int(r[3]), roll))
        return days

    def _label(self, role: str, k: int, t: int) -> str:
        if role == "TIME_EXIT":
            return "DATA_DEFECT" if t - self._exit_ms > self.spec.late_ms else role
        if role == "SIGNAL_EXIT":
            assert self._exit_reopen is not None
            return "DATA_DEFECT" if t - self._exit_reopen > self.spec.late_ms else role
        return role

    # --- ticks -------------------------------------------------------------------------------------------------
    def _tick(self, tick: Any) -> None:
        k = self._n
        self._n += 1
        t = int(tick.ts_event) // 1_000_000
        b, a = round(float(tick.bid_price) * self.scale), round(float(tick.ask_price) * self.scale)
        self._cur = (k, t, b, a)
        if self._pos != 0:
            self._close_bars(t)
            self._monitor(k, t, b, a)
            if self._sl_px is not None:
                px, self._sl_px = self._sl_px, None
                self._pend_exit = None
                self._book_exit(k, t, b, a, px, "SL")
            elif not self._exiting:
                if self._pend_exit is not None and t >= self._pend_exit:
                    self._exit_reopen, self._pend_exit = self._pend_exit, None
                    self._exit("SIGNAL_EXIT")
                elif t >= self._exit_ms:
                    self._exit("TIME_EXIT")
                # END_OF_TEST waits for the last tick's bars to close (_post_tick): the reference judges those bars with the
                # position still open (IN_POSITION) and only then ends the test
        if self._exiting:
            self._ctx = (k, t, b, a)
            return
        self._post_tick((k, t, b, a))

    def _post_tick(self, cur: Tick) -> None:
        k, t = cur[0], cur[1]
        self._close_bars(t)
        if self._pend_entry is not None and t >= self._pend_entry[0] and self._pos == 0 and self._pending_entry is None:
            reo, r, key, roll = self._pend_entry
            self._pend_entry = None
            decision, reason = self._signal4(cur, r, key, roll, reo)
            self._row_entry(key, decision, reason)
        if self._p < len(self._days):  # the tick belongs to the bar of day p (t <= its close)
            raw = self._raw(cur)
            self._rmin = raw if self._rn == 0 else min(self._rmin, raw)
            self._rmax = raw if self._rn == 0 else max(self._rmax, raw)
            self._rlast = raw
            self._rn += 1
        self._prev_ts = t
        if k == self.last:
            self._close_bars(2**62)
            if self._pend_entry is not None:  # no tick at or after the reopen: the event tick is the last one
                reo, r, key, roll = self._pend_entry
                self._pend_entry = None
                decision, reason = self._signal4(cur, r, key, roll, reo, e_exists=False)
                self._row_entry(key, decision, reason)
            if self._pos != 0 and not self._exiting:  # the test ends with the position open: leave on the last tick
                self._eot_wait = True
                self._ctx = None
                self._exit("END_OF_TEST")
                return  # ``finished`` once the exit has filled (_filled)
            self.finished = True

    def _filled(self, event: Any) -> None:
        super()._filled(event)
        if self._eot_wait and self._pos == 0 and self.error is None:
            self.finished = True

    def _row_entry(self, key: str, decision: str, reason: str) -> None:
        for i in range(len(self.result.days) - 1, -1, -1):
            if self.result.days[i][0] == key:
                self.result.days[i] = (*self.result.days[i][:8], decision, reason)
                return
        raise EngineRejection(f"no day row {key} for the entry decision")

    def _close_bars(self, t: int) -> None:
        """Close every bar whose close lies before ``t``."""
        while self._p < len(self._days) and self._days[self._p][5] < t:
            key, _, _, _, _, roll = self._days[self._p]
            if self._rn == 0:
                self.result.days.append((key, 0, 0, 0, 0, 0, self._atr, 0, "NO_SIGNAL", "NO_BAR"))
                self._p += 1
                self._reset_day()
                continue
            hh, ll, cc = self._rmax, self._rmin, self._rlast
            tr = 0
            if self._closes:
                pc = self._closes[-1]
                tr = max(hh - ll, abs(hh - pc), abs(ll - pc))
                self._trs.append(tr)
                if len(self._trs) == ATR_DAYS:
                    self._atr = (sum(self._trs) * FP + ATR_DAYS // 2) // ATR_DAYS
                elif len(self._trs) > ATR_DAYS:
                    self._atr = ((ATR_DAYS - 1) * self._atr + tr * FP + ATR_DAYS // 2) // ATR_DAYS
            self._closes.append(cc)
            var: Variant = self.variant  # type: ignore[assignment]
            need = max(var.n, ATR_DAYS) + 1
            reo = reopen_ms(key, roll, self.symbol)  # type: ignore[arg-type]
            r = 0
            decision, reason = "NO_SIGNAL", ""
            if len(self._closes) < need or self._atr < 0:
                reason = "WARMUP_BARS"
            else:
                r = cc - self._closes[-1 - var.n]
                if self._pos != 0 or self._pending_entry is not None:
                    if self._pos != 0 and r != 0 and (r > 0) != (self._pos > 0) and self._pend_exit is None:
                        self._pend_exit = reo
                    reason = "IN_POSITION"
                elif date.fromisoformat(key).weekday() > 2:
                    reason = "NOT_ENTRY_DAY"
                elif r == 0:
                    reason = "R_ZERO"
                else:
                    decision = "SIGNAL"
                    self._pend_entry = (reo, r, key, roll)
            self.result.days.append((key, self._rn, hh, ll, cc, tr, self._atr, r, decision, reason))
            self._p += 1
            self._reset_day()

    def _signal4(self, cur: Tick, r: int, key: str, roll: int, reo: int, e_exists: bool = True) -> tuple[str, str]:
        spec = self.spec
        k, t, b, a = cur
        long = r > 0
        side = "L" if long else "S"
        fill = a if long else b
        dist = (2 * self._atr + FP // 2) // FP
        stop = fill - dist if long else fill + dist
        late = spec.late_ms
        steps, skip, skip_stop = 0, "", 0
        if k < self.trade_from:
            skip = "WARMUP_DATA"
        elif not e_exists or k >= self.last:
            skip = "LAST_TICK"
        elif holiday_week(date.fromisoformat(key), self.symbol):  # type: ignore[arg-type]
            skip = "SKIPPED_HOLIDAY_WEEK"
        elif self.in_gap is not None and self.in_gap(roll - late - 1, t if t - reo <= late else reo + late):
            skip = "SKIPPED_BLOCKED:gap"
        elif t - reo > late:
            skip = "SKIPPED_BLOCKED:late"
        elif self.blocked is not None and int(self.blocked[k]) != 0:
            skip = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(self.blocked[k])]
        else:
            skip_stop = stop
            if dist < spec.cost_mult * spec.s_med:
                skip = "SKIPPED_COST"
            elif dist <= 0 or ((b <= stop) if long else (a >= stop)):
                skip = "SKIPPED_BEYOND_LEVEL"
            else:
                steps = min(math.floor(spec.risk * self._balance / (dist * self.step_value) + 1e-9), self.max_steps)
                margin = steps * spec.lot_step * spec.contract_size * fill / self.scale / spec.leverage
                if steps < self.min_steps:
                    skip = "SKIPPED_SIZE"
                elif margin > self._balance or (spec.margin_covers_stop and margin >= self._balance - dist * steps * self.step_value):
                    skip = "SKIPPED_MARGIN"
        if skip:
            shown = steps if skip in ("SKIPPED_SIZE", "SKIPPED_MARGIN") else 0
            self.result.events.append((k, t, "SKIP", side, fill, skip_stop, shown, skip))
            return "SKIP", skip
        if self._pos != 0 or self._pending_entry is not None or self._exiting:
            raise EngineRejection("entry while a position is still open")
        iso = date.fromisoformat(key).isocalendar()
        order = self.order_factory.market(self.inst.id, OrderSide.BUY if long else OrderSide.SELL,
                                          Quantity.from_int(steps * self.units_per_step))
        self._roles[order.client_order_id.value] = "ENTRY"
        self._pending_entry = (1 if long else -1, stop, steps, self._weeks[(iso[0], iso[1])], roll)
        self._target = None
        self._exit_reopen = None
        self.submit_order(order)
        return "ENTRY", "SIGNAL"


def run(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, windows: Sequence[Sequence[int | str]], spec: Spec, variant: Variant,
        trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
        blocked: np.ndarray | None = None, chunk_ticks: int = DEFAULT_CHUNK_TICKS, *, signal_bid: np.ndarray | None = None) -> Log:
    n = len(ts_ms)
    if n == 0:
        raise ValueError("f4_nautilus.run: no ticks")
    if len(bid) != n or len(ask) != n or (signal_bid is not None and len(signal_bid) != n):
        raise ValueError("f4_nautilus.run: array lengths differ")
    engine, inst = build_engine(spec)  # type: ignore[arg-type]
    strategy = F4Strategy(inst, spec, variant, windows, n, trade_from, in_gap, ZERO if costs is None else costs, blocked, signal_bid)
    engine.add_strategy(strategy)
    try:
        run_chunked(engine, inst, ts_ms, bid, ask, spec.digits, chunk_ticks, QUOTE_SIZE)
    finally:
        engine.dispose()
    if strategy.error is not None:
        raise strategy.error
    if not strategy.finished:
        raise EngineRejection(f"the engine delivered {strategy._n} of {n} ticks")
    return strategy.result
