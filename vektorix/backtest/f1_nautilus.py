"""F1 (Asian-range breakout) as a NautilusTrader strategy: the second implementation of the F1 parity contract.

PARITY TOOL, NOT A BACKTEST. ``run`` has the signature and return type of ``f1_reference.run`` and must produce the
same ``days`` / ``events`` / ``costs`` logs. Engine work: the entry and the time / end-of-test exits are real market
orders, the stop a real stop-market order and the target a real LIMIT order, both bound to the position; every price
of an ENTRY / EXIT row comes from a fill event. Strategy work: the range, the trigger and every skip decision are built
from the ticks the strategy is handed one at a time; only the day table, the cost ledger and the log types are shared.

Event order inside one tick (Nautilus 1.231, as used by ``f2_nautilus``): resting stop / limit orders are filled
BEFORE ``on_quote_tick`` of the tick; a market order sent inside ``on_quote_tick`` fills on the same tick after the
callback. So a stop or target fill is only recorded when it arrives and booked at the start of that tick's callback;
the entry fill (after the trigger tick's callback) places the stop and the target, which therefore never see the entry
tick; a time exit defers the day processing of its tick to the exit fill (log order and balance as in the reference).
A target fill is booked at its order price with no slippage (D-106); the engine's fill price is checked against it.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.objects import Price, Quantity
from nautilus_trader.trading.strategy import Strategy, StrategyConfig

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.f1_reference import Log, Spec, Variant
from vektorix.backtest.f2_nautilus import build_engine
from vektorix.backtest.f2_reference import round_half_up
from vektorix.backtest.nautilus_feed import DEFAULT_CHUNK_TICKS, run_chunked
from vektorix.backtest.turtle_nautilus import QUOTE_SIZE, EngineRejection

__all__ = ["EngineRejection", "F1Strategy", "run"]

Tick = tuple[int, int, int, int]  # tick index, ts_ms, bid, ask
MINUTE_MS = 60_000


class F1Strategy(Strategy):  # type: ignore[misc]
    def __init__(self, inst: Any, spec: Spec, variant: Variant, windows: Sequence[Sequence[int | str]], n_ticks: int,
                 trade_from: int, in_gap: Callable[[int, int], bool] | None, costs: Costs, blocked: np.ndarray | None,
                 signal_bid: np.ndarray | None, strategy_id: str = "F1-001", signal_ask: np.ndarray | None = None) -> None:
        super().__init__(StrategyConfig(strategy_id=strategy_id))
        self.inst, self.spec, self.variant, self.trade_from, self.in_gap = inst, spec, variant, trade_from, in_gap
        self.costs, self.blocked, self.signal_bid, self.signal_ask = costs, blocked, signal_bid, signal_ask
        self.scale = 10**spec.digits
        self.step_value = spec.contract_size * spec.lot_step / self.scale
        self.units_per_step = round(spec.contract_size * spec.lot_step)
        self.min_steps = round_half_up(spec.lot_min / spec.lot_step)
        self.max_steps = round_half_up(spec.lot_max / spec.lot_step)
        self.last = n_ticks - 1
        self.result = Log()
        self.error: BaseException | None = None
        self.finished = False
        self._days = self._parse_days(windows)
        self._p = 0
        self._reset_day()
        self._n = 0
        self._cur: Tick = (-1, 0, 0, 0)
        self._balance = spec.start_balance
        self._pos = 0
        self._entry_px = self._stop_px = self._steps = self._exit_ms = self._rollover_ms = 0
        self._target: int | None = None
        self._margin = 0.0
        self._entry_booked = self._entry_ms = 0
        self._sl_px: int | None = None
        self._tp_px: int | None = None
        self._position_id: Any = None
        self._stop_order: Any = None
        self._tp_order: Any = None
        self._roles: dict[str, str] = {}
        self._cancelled: set[str] = set()
        self._pending_entry: tuple[int, int, int, int, int | None] | None = None
        self._exiting = False
        self._ctx: Tick | None = None

    @staticmethod
    def _parse_days(windows: Sequence[Sequence[int | str]]) -> list[tuple[str, int, int, int, int, int]]:
        days = [(str(r[0]), int(r[1]), int(r[2]), int(r[3]), int(r[4]), int(r[6])) for r in windows]
        prev_exit = -1
        for key, a0, a1, e1, ex, _roll in days:
            if not (a0 < a1 < e1 < ex and prev_exit < a0):
                raise ValueError(f"day table row {key}: need a0 < a1 < e1 < exit and the previous exit before a0")
            prev_exit = ex
        return days

    def _reset_day(self) -> None:
        self._rn = self._rmin = self._rmax = self._rminutes = 0
        self._rlast_minute = -1
        self._closed = False  # the range of the current day is final (a tick at or after a1 was seen)
        self._valid = False  # the closed range can trigger (not thin, not flat)

    # --- engine callbacks --------------------------------------------------------------------------------------
    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.inst.id)

    def on_order_rejected(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order rejected: {event}")

    def on_order_denied(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order denied: {event}")

    def on_order_cancel_rejected(self, event: Any) -> None:
        # the venue drops a reduce-only order of a position that has just closed (stop / target of an OCO pair); a
        # cancel we sent for such an order is then "not found", which is the intended end state
        if event.client_order_id.value in self._cancelled and "not found" in str(event.reason):
            return
        self.error = self.error or EngineRejection(f"order cancel rejected: {event}")

    def on_quote_tick(self, tick: Any) -> None:
        if self.error is not None:
            return
        try:
            self._tick(tick)
        except Exception as exc:
            self.error = exc

    def on_order_filled(self, event: Any) -> None:
        if self.error is not None:
            return
        try:
            self._filled(event)
        except Exception as exc:
            self.error = exc

    # --- ticks -------------------------------------------------------------------------------------------------
    def _raw(self, cur: Tick) -> int:
        return cur[2] if self.signal_bid is None else int(self.signal_bid[cur[0]])

    def _raw_ask(self, cur: Tick) -> int:
        return cur[3] if self.signal_ask is None else int(self.signal_ask[cur[0]])

    def _tick(self, tick: Any) -> None:
        k = self._n
        self._n += 1
        t = int(tick.ts_event) // 1_000_000
        b, a = round(float(tick.bid_price) * self.scale), round(float(tick.ask_price) * self.scale)
        self._cur = (k, t, b, a)
        if self._pos != 0:
            self._monitor(k, t, b, a)
            if self._sl_px is not None:
                px, self._sl_px = self._sl_px, None
                self._book_exit(k, t, b, a, px, "SL")
            elif self._tp_px is not None:
                px, self._tp_px = self._tp_px, None
                self._book_exit(k, t, b, a, px, "TP")
            elif not self._exiting:
                if t >= self._exit_ms:
                    self._exit("TIME_EXIT")
                elif k == self.last:
                    self._exit("END_OF_TEST")
        if self._exiting:
            self._ctx = (k, t, b, a)
            return
        self._post_tick((k, t, b, a))

    def _post_tick(self, cur: Tick) -> None:
        self._advance(cur)
        if cur[0] == self.last:
            while self._p < len(self._days):
                self._close_range()
                self._row("NO_SIGNAL", self._no_signal_reason(), -1)
            self.finished = True

    def _no_signal_reason(self) -> str:
        if self._rminutes < self.spec.min_minutes:
            return "THIN_WINDOW"
        if self._rmax == self._rmin:
            return "FLAT_RANGE"
        return "NO_BREAK"

    def _close_range(self) -> None:
        if not self._closed:
            self._closed = True
            self._valid = self._rminutes >= self.spec.min_minutes and self._rmax != self._rmin

    def _advance(self, cur: Tick) -> None:
        t = cur[1]
        raw = self._raw(cur)
        while self._p < len(self._days):
            _, a0, a1, e1, _, _ = self._days[self._p]
            if t < a0:
                return
            if t < a1:
                self._rmin = raw if self._rn == 0 else min(self._rmin, raw)
                self._rmax = raw if self._rn == 0 else max(self._rmax, raw)
                minute = t // MINUTE_MS
                if self._rn == 0 or minute != self._rlast_minute:
                    self._rminutes += 1
                    self._rlast_minute = minute
                self._rn += 1
                return
            self._close_range()
            if t >= e1 or not self._valid:
                self._row("NO_SIGNAL", self._no_signal_reason(), -1)
                continue  # this tick may belong to a later day
            b_ = self.spec.s_med
            raw_ask = self._raw_ask(cur)
            if raw_ask >= self._rmax + b_ or raw <= self._rmin - b_:
                decision, reason = self._signal(cur, raw_ask >= self._rmax + b_)  # long: raw ask; both sides: long wins
                self._row(decision, reason, t)
            return

    def _row(self, decision: str, reason: str, trig_ts: int) -> None:
        key = self._days[self._p][0]
        h, lo = (self._rmax, self._rmin) if self._rn > 0 else (0, 0)
        self.result.days.append((key, self._rn, self._rminutes, h, lo, trig_ts, decision, reason))
        self._p += 1
        self._reset_day()

    def _monitor(self, k: int, t: int, b: int, a: int) -> None:
        long = self._pos > 0
        quote = b if long else a
        equity = self._balance + self._pos * (quote - self._entry_px) * self._steps * self.step_value
        if equity <= self._margin:
            self.result.events.append((k, t, "RISK_ALERT", "L" if long else "S", quote, self._stop_px, self._steps, "MARGIN_LEVEL"))

    def _cancel_resting(self) -> None:
        for order in (self._stop_order, self._tp_order):
            if order is not None and order.is_open:
                self._cancelled.add(order.client_order_id.value)
                self.cancel_order(order)
        self._stop_order = self._tp_order = None

    def _exit(self, role: str) -> None:
        self._cancel_resting()
        order = self.order_factory.market(self.inst.id, OrderSide.SELL if self._pos > 0 else OrderSide.BUY,
                                          Quantity.from_int(self._steps * self.units_per_step), reduce_only=True)
        self._roles[order.client_order_id.value] = role
        self._exiting = True
        self.submit_order(order, position_id=self._position_id)

    def _signal(self, cur: Tick, long: bool) -> tuple[str, str]:
        spec = self.spec
        k, t, b, a = cur
        _, a0, _, _, ex, roll = self._days[self._p]
        side = "L" if long else "S"
        fill = a if long else b
        h, lo = self._rmax, self._rmin
        stop = lo - spec.s_med if long else h + spec.s_med
        dist = fill - stop if long else stop - fill
        dist_raw = (self._raw_ask(cur) - stop) if long else (stop - self._raw(cur))  # L3 on the raw fill (Q-7)
        target = None
        if self.variant.tp is not None:
            move = int(self.variant.tp * (h - lo))
            target = fill + move if long else fill - move
        steps, skip, skip_stop = 0, "", 0
        if k < self.trade_from:
            skip = "WARMUP_DATA"
        elif k >= self.last:
            skip = "LAST_TICK"
        elif self.in_gap is not None and self.in_gap(a0 - spec.late_ms - 1, t):
            skip = "SKIPPED_BLOCKED:gap"
        elif self.blocked is not None and int(self.blocked[k]) != 0:
            skip = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(self.blocked[k])]
        else:
            skip_stop = stop
            if dist_raw < spec.cost_mult * spec.s_med:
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
        order = self.order_factory.market(self.inst.id, OrderSide.BUY if long else OrderSide.SELL,
                                          Quantity.from_int(steps * self.units_per_step))
        self._roles[order.client_order_id.value] = "ENTRY"
        self._pending_entry = (1 if long else -1, stop, steps, ex, roll)
        self._target = target
        self.submit_order(order)
        return "ENTRY", "SIGNAL"

    # --- fills -------------------------------------------------------------------------------------------------
    def _filled(self, event: Any) -> None:
        role = self._roles.get(event.client_order_id.value)
        if role is None:
            raise EngineRejection(f"fill of an unknown order: {event}")
        px = round(float(event.last_px) * self.scale)
        units = round(float(event.last_qty))
        k, t, b, a = self._cur
        if role == "ENTRY":
            assert self._pending_entry is not None
            sign, stop, steps, ex, roll = self._pending_entry
            if units != steps * self.units_per_step:
                raise EngineRejection(f"partial entry fill: {units} units for {steps} steps")
            self._pending_entry = None
            self._pos, self._entry_px, self._steps, self._exit_ms, self._rollover_ms = sign, px, steps, ex, roll
            self._position_id = event.position_id
            self._stop_px = stop
            self._margin = steps * self.spec.lot_step * self.spec.contract_size * px / self.scale / self.spec.leverage
            self._entry_booked = self.costs.exec_price(px, sign > 0, a - b)
            self._entry_ms = t
            self.result.events.append((k, t, "ENTRY", "L" if sign > 0 else "S", px, stop, steps, "SIGNAL"))
            self._monitor(k, t, b, a)
            close_side = OrderSide.SELL if sign > 0 else OrderSide.BUY
            sl = self.order_factory.stop_market(self.inst.id, close_side, event.last_qty,
                                                Price(stop / self.scale, self.spec.digits), reduce_only=True)
            self._roles[sl.client_order_id.value] = "SL"
            self._stop_order = sl
            self.submit_order(sl, position_id=event.position_id)
            if self._target is not None:
                tp = self.order_factory.limit(self.inst.id, close_side, event.last_qty,
                                              Price(self._target / self.scale, self.spec.digits), reduce_only=True)
                self._roles[tp.client_order_id.value] = "TP"
                self._tp_order = tp
                self.submit_order(tp, position_id=event.position_id)
            return
        if units != self._steps * self.units_per_step:
            raise EngineRejection(f"partial exit fill: {units} units for {self._steps} steps")
        if self._pos == 0:
            raise EngineRejection(f"exit fill without an open position: {event}")
        if role in ("SL", "TP"):  # resting orders fill BEFORE on_quote_tick of their tick: record, the tick books it
            if role == "SL":
                self._sl_px, self._stop_order = px, None
            else:
                if px != self._target:
                    raise EngineRejection(f"limit target filled at {px}, not at {self._target}")
                self._tp_px, self._tp_order = px, None
            self._cancel_resting()
            return
        self._book_exit(k, t, b, a, px, role)
        self._exiting = False
        ctx, self._ctx = self._ctx, None
        if ctx is not None:
            self._post_tick(ctx)

    def _label(self, role: str, k: int, t: int) -> str:
        """DATA_DEFECT relabelling of an exit (F1 / F3: the exit tick at or after the day's rollover)."""
        if role != "END_OF_TEST" and t >= self._rollover_ms:
            return "DATA_DEFECT" if role == "TIME_EXIT" else role + "_DATA_DEFECT"
        return role

    def _book_exit(self, k: int, t: int, b: int, a: int, px: int, role: str) -> None:
        long = self._pos > 0
        exit_booked = px if role == "TP" else self.costs.exec_price(px, not long, a - b)  # TP: limit, no slippage (D-106)
        role = self._label(role, k, t)
        weight, swap = self.costs.swap_for(self._pos, self._entry_ms, t, self._steps, self.step_value, self._entry_px)
        commission = self.costs.commission_usd(self._steps, self.spec.lot_step)
        self._balance += self._pos * (exit_booked - self._entry_booked) * self._steps * self.step_value + swap - commission
        self.result.costs.append((k, abs(self._entry_booked - self._entry_px), abs(exit_booked - px), weight, swap, commission))
        self.result.events.append((k, t, "EXIT", "L" if long else "S", px, self._stop_px, self._steps, role))
        self._pos = 0
        self._target = None


def run(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, windows: Sequence[Sequence[int | str]], spec: Spec, variant: Variant,
        trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
        blocked: np.ndarray | None = None, chunk_ticks: int = DEFAULT_CHUNK_TICKS, *, signal_bid: np.ndarray | None = None,
        signal_ask: np.ndarray | None = None) -> Log:
    n = len(ts_ms)
    if n == 0:
        raise ValueError("f1_nautilus.run: no ticks")
    if len(bid) != n or len(ask) != n or (signal_bid is not None and len(signal_bid) != n) or (
            signal_ask is not None and len(signal_ask) != n):
        raise ValueError("f1_nautilus.run: array lengths differ")
    engine, inst = build_engine(spec)  # type: ignore[arg-type]  # same fields as the F2 spec
    strategy = F1Strategy(inst, spec, variant, windows, n, trade_from, in_gap, ZERO if costs is None else costs, blocked, signal_bid,
                         signal_ask=signal_ask)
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
