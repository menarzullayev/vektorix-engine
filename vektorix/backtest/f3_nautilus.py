"""F3 (session overreaction reversal) as a NautilusTrader strategy: the second implementation of the F3 parity contract.

PARITY TOOL, NOT A BACKTEST. Same contract as ``f3_reference.run``. The order machinery (market entry on the trigger
tick, server stop, LIMIT target filled at its price, time / end-of-test market exits, the fill bookkeeping, the
DATA_DEFECT labels and the in-tick event order) is ``f1_nautilus.F1Strategy``; this class replaces only the day logic,
built from the ticks it is handed one at a time:

* ``O`` = raw bid of the last tick with ``ts <= t0`` (the tick before the first tick after ``t0``);
* session ticks ``t0 <= ts < t0 + 6 h``: min / max / distinct minutes; the history gets the day's range when the
  session is closed (the first tick at or after ``t0 + 6 h``, or the end of the data) and it has >= 300 minutes;
* trigger on the first session tick past ``O +- ceil(m * M20s)``; the day row is written when the session closes.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.objects import Quantity

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.f1_nautilus import F1Strategy, Tick
from vektorix.backtest.f2_nautilus import build_engine
from vektorix.backtest.f2_reference import median_points
from vektorix.backtest.f3_reference import M20_DAYS, SESSION_MS, Log, Spec, Variant
from vektorix.backtest.nautilus_feed import DEFAULT_CHUNK_TICKS, run_chunked
from vektorix.backtest.turtle_nautilus import QUOTE_SIZE, EngineRejection

__all__ = ["F3Strategy", "run"]
MINUTE_MS = 60_000


class F3Strategy(F1Strategy):
    def __init__(self, inst: Any, spec: Spec, variant: Variant, windows: Sequence[Sequence[int | str]], n_ticks: int,
                 trade_from: int, in_gap: Callable[[int, int], bool] | None, costs: Costs, blocked: np.ndarray | None,
                 signal_bid: np.ndarray | None) -> None:
        self._history: list[int] = []
        self._prev_raw: tuple[int, int] | None = None  # (ts, raw bid) of the previous tick
        super().__init__(inst, spec, variant, windows, n_ticks, trade_from, in_gap, costs, blocked, signal_bid, "F3-001")  # type: ignore[arg-type]
        self.result = Log()

    @staticmethod
    def _parse_days(windows: Sequence[Sequence[int | str]]) -> list[tuple[str, int, int, int, int, int]]:
        # stored as (key, t0, s_end, s_end, exit, rollover) so F1Strategy's index of exit (4) and rollover (5) still hold
        days = []
        prev_exit = -1
        for r in windows:
            key, t0, ex, roll = str(r[0]), int(r[1]), int(r[3]), int(r[5])
            s_end = t0 + SESSION_MS
            if not (t0 < s_end <= ex and prev_exit < t0):
                raise ValueError(f"day table row {key}: need t0 + 6 h <= exit and the previous exit before t0")
            prev_exit = ex
            days.append((key, t0, s_end, s_end, ex, roll))
        return days

    def _reset_day(self) -> None:
        super()._reset_day()
        self._open: tuple[int, int] | None = None
        self._open_done = False
        self._decided = False
        self._row_state: tuple[str, str, int] = ("NO_SIGNAL", "", -1)

    def _m20(self) -> int | None:
        return None if len(self._history) < M20_DAYS else median_points(self._history[-M20_DAYS:])

    def _close_day(self) -> None:
        key, t0, _, _, _, _ = self._days[self._p]
        if not self._open_done:  # the data ended before any tick after t0: O is the last tick seen
            self._open, self._open_done = self._prev_raw, True
        m20 = self._m20()
        decision, reason, trig = self._row_state
        if not self._decided:
            decision, trig = "NO_SIGNAL", -1
            if m20 is None:
                reason = "WARMUP_M20"
            elif self._open is None or t0 - self._open[0] > self.spec.late_ms:
                reason = "NO_OPEN"
            else:
                reason = "NO_TRIGGER"
        ts_open, o = self._open if self._open is not None else (-1, 0)
        s_min, s_max = (self._rmin, self._rmax) if self._rn > 0 else (0, 0)
        self.result.days.append((key, ts_open, o, self._rn, self._rminutes, s_min, s_max,
                                 math.nan if m20 is None else float(m20), trig, decision, reason))  # type: ignore[arg-type]
        if self._rminutes >= self.spec.min_minutes:
            self._history.append(self._rmax - self._rmin)
        self._p += 1
        self._reset_day()

    def _post_tick(self, cur: Tick) -> None:
        self._advance(cur)
        self._prev_raw = (cur[1], self._raw(cur))
        if cur[0] == self.last:
            while self._p < len(self._days):
                self._close_day()
            self.finished = True

    def _advance(self, cur: Tick) -> None:
        t, raw = cur[1], self._raw(cur)
        while self._p < len(self._days):
            _, t0, s_end, _, _, _ = self._days[self._p]
            if not self._open_done and t > t0:
                self._open, self._open_done = self._prev_raw, True
            if t >= s_end:
                self._close_day()
                continue
            if t < t0:
                return
            self._rmin = raw if self._rn == 0 else min(self._rmin, raw)
            self._rmax = raw if self._rn == 0 else max(self._rmax, raw)
            minute = t // MINUTE_MS
            if self._rn == 0 or minute != self._rlast_minute:
                self._rminutes += 1
                self._rlast_minute = minute
            self._rn += 1
            if not self._decided:
                m20 = self._m20()
                if m20 is not None and self._open is not None and t0 - self._open[0] <= self.spec.late_ms:
                    var: Variant = self.variant  # type: ignore[assignment]
                    thr = -(-var.m.numerator * m20 // var.m.denominator)
                    o = self._open[1]
                    if raw >= o + thr or raw <= o - thr:
                        self._decided = True
                        decision, reason = self._signal3(cur, raw <= o - thr, m20, o)
                        self._row_state = (decision, reason, t)
            return

    def _signal3(self, cur: Tick, long: bool, m20: int, o: int) -> tuple[str, str]:
        spec = self.spec
        k, t, b, a = cur
        _, t0, _, _, ex, roll = self._days[self._p]
        var: Variant = self.variant  # type: ignore[assignment]
        mn, md = var.m.numerator, var.m.denominator
        side = "L" if long else "S"
        fill = a if long else b
        dist = (mn * m20 + md) // (2 * md)
        stop = fill - dist if long else fill + dist
        steps, skip, skip_stop = 0, "", 0
        if k < self.trade_from:
            skip = "WARMUP_DATA"
        elif k >= self.last:
            skip = "LAST_TICK"
        elif self.in_gap is not None and self.in_gap(t0 - spec.late_ms - 1, t):
            skip = "SKIPPED_BLOCKED:gap"
        elif self.blocked is not None and int(self.blocked[k]) != 0:
            skip = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(self.blocked[k])]
        else:
            skip_stop = stop
            if dist < spec.cost_mult * spec.s_med:
                skip = "SKIPPED_COST"
            elif dist <= 0 or ((b <= stop or b >= o) if long else (a >= stop or a <= o)):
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
        order = self.order_factory.market(self.inst.id, OrderSide.BUY if long else OrderSide.SELL,
                                          Quantity.from_int(steps * self.units_per_step))
        self._roles[order.client_order_id.value] = "ENTRY"
        self._pending_entry = (1 if long else -1, stop, steps, ex, roll)
        self._target = o
        self.submit_order(order)
        return "ENTRY", "SIGNAL"


def run(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, windows: Sequence[Sequence[int | str]], spec: Spec, variant: Variant,
        trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
        blocked: np.ndarray | None = None, chunk_ticks: int = DEFAULT_CHUNK_TICKS, *, signal_bid: np.ndarray | None = None) -> Log:
    n = len(ts_ms)
    if n == 0:
        raise ValueError("f3_nautilus.run: no ticks")
    if len(bid) != n or len(ask) != n or (signal_bid is not None and len(signal_bid) != n):
        raise ValueError("f3_nautilus.run: array lengths differ")
    engine, inst = build_engine(spec)  # type: ignore[arg-type]
    strategy = F3Strategy(inst, spec, variant, windows, n, trade_from, in_gap, ZERO if costs is None else costs, blocked, signal_bid)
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
