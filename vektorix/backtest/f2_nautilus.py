"""F2 (London-hour intraday momentum) as a NautilusTrader strategy: the second implementation of the parity contract (F2_SPEC_DRAFT v0.4).

PARITY TOOL, NOT A BACKTEST. ``run`` has the signature (plus ``chunk_ticks``) and the return type of ``f2_reference.run`` and
must produce the same decision log: the ``days`` table, the ``events`` and the ``costs`` rows. No performance figure is
computed or returned. Costs (SS-50) are booked in the strategy's private ledger exactly as in the reference; the engine
itself fills at the raw quote prices and its commission is not used.

What is engine work and what is strategy work:

* the engine fills every order: the entry and the time / end-of-test exits are real market orders, the stop is a real
  stop-market order bound to the position (the engine, not this code, triggers it); every price and quantity of an ENTRY /
  EXIT row comes from a fill event;
* v0.4: the signal (``B(t0)``, ``B(t1)``, window min / max, M20) is built from the RAW bid ``signal_bid[k]`` of the tick index
  ``k`` the strategy counts itself, the execution (fills, stop, exit prices, slippage) from the quotes the engine is fed
  (the stressed view); a thin window (fewer than ``spec.min_minutes`` distinct UTC minutes with a tick) is
  ``NO_SIGNAL`` / ``THIN_WINDOW`` and stays out of the history; the gap test spans ``[t0 - 5 min, ts[e]]``; an exit tick
  at or after the day's ``rollover_ms`` (``ts >= rollover_ms``) is labelled ``DATA_DEFECT`` / ``SL_DATA_DEFECT``;
* the strategy is independent of the reference's array arithmetic: it receives the ticks one at a time and builds the
  ``days`` table itself (``B(t0)``, ``B(t1)``, the window min / max / count, the M20 history and its integer median, the
  signal, the entry candidate and every skip decision) from the ticks it is handed. Only the day table (``windows``), the
  ``costs`` ledger, ``round_half_up`` and the log types are shared.

Event order inside one tick (SS-11), as measured on Nautilus 1.231 (see the tests and ``turtle_nautilus``):

* a resting stop order is evaluated and filled BEFORE ``on_quote_tick`` of the same tick, at the tick's own price;
* a market order submitted inside ``on_quote_tick`` is filled on the SAME tick; its fill event arrives after
  ``on_quote_tick`` has returned.

Consequences used here:

* the stop fill of tick ``j`` is only RECORDED when it arrives (``_sl_px``); the exit is booked at the start of
  ``on_quote_tick`` of tick ``j``, where the tick's own quote, timestamp and spread are known. The position is therefore still
  "open" for the risk monitor of tick ``j`` (the reference evaluates it before the exit is booked, so RISK_ALERT precedes
  EXIT) and a stop and a time exit on one tick give ``SL`` (the engine fills the stop first, no time exit is sent);
* the entry fill (after the callback of the entry tick) is where the entry row, the entry-tick risk check and the stop order
  are produced, so the stop never sees the entry tick (the reference scans from the next tick);
* a time / end-of-test exit is a market order of the tick that sends it. When it is in flight, the day processing of that
  tick (which may take the entry decision of a later day, sized from the balance after the exit) is deferred to the exit's
  fill callback, which keeps the reference's log order (the exit rows of day ``d`` before the rows of day ``d + 1``).

Days are finalised in streaming fashion. ``B(t)`` is the bid of the last tick with ``ts <= t``, so it is known when the first
tick with ``ts > t`` arrives (the previous tick); that first tick after ``t1`` is the entry candidate ``e``. A tick may pass
several ``t1`` at once (a data hole), and the days that are still open when the data ends are finalised after the last tick
with "no entry candidate".

Engine rejections and denials raise ``EngineRejection`` after the run (exceptions inside Nautilus callbacks would otherwise
be swallowed). ``run`` feeds the ticks in chunks (``nautilus_feed.run_chunked``). Known limit: a stop price that is not
positive cannot be expressed as a Nautilus ``Price`` and raises (never happens for FX / gold levels).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Any

import numpy as np
from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import EUR, USD
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide
from nautilus_trader.model.identifiers import InstrumentId, Symbol
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.trading.strategy import Strategy, StrategyConfig

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.f2_reference import Log, Spec, Variant, round_half_up
from vektorix.backtest.nautilus_feed import DEFAULT_CHUNK_TICKS, run_chunked
from vektorix.backtest.turtle_nautilus import ACCOUNT_USD, QUOTE_SIZE, VENUE, EngineRejection

__all__ = ["EngineRejection", "F2Strategy", "build_engine", "make_instrument", "make_strategy", "run"]

Tick = tuple[int, int, int, int]  # tick index, ts_ms, bid, ask (points): the quotes the engine executes on
Ref = tuple[int, int, int]  # tick index, ts_ms, RAW bid: the tick that gives B(t)
MINUTE_MS = 60_000


def make_instrument(spec: Spec) -> CurrencyPair:
    """A USD-quoted pair whose price precision is ``spec.digits`` and whose size unit is one base unit."""
    units_per_step = spec.contract_size * spec.lot_step
    if abs(units_per_step - round(units_per_step)) > 1e-9 or round(units_per_step) < 1:
        raise ValueError(f"one lot step must be a whole number of units, got {units_per_step}")
    return CurrencyPair(
        instrument_id=InstrumentId(Symbol("EURUSD"), VENUE),
        raw_symbol=Symbol("EURUSD"),
        base_currency=EUR,
        quote_currency=USD,
        price_precision=spec.digits,
        size_precision=0,
        price_increment=Price(1 / 10**spec.digits, spec.digits),
        size_increment=Quantity.from_int(1),
        lot_size=Quantity.from_int(1),
        margin_init=Decimal("0.01"),
        margin_maint=Decimal("0.01"),
        maker_fee=Decimal(0),
        taker_fee=Decimal(0),
        ts_event=0,
        ts_init=0,
    )


def _median(values: list[int]) -> int:
    """Median of integers; an even count gives the mean of the middle pair rounded half up, computed in integers."""
    s = sorted(values)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2] + 1) // 2


class F2Strategy(Strategy):  # type: ignore[misc]
    def __init__(self, inst: CurrencyPair, spec: Spec, variant: Variant, windows: Sequence[Sequence[int | str]], n_ticks: int,
                 trade_from: int, in_gap: Callable[[int, int], bool] | None, costs: Costs, blocked: np.ndarray | None = None,
                 strategy_id: str = "F2-001", order_id_tag: str | None = None, signal_bid: np.ndarray | None = None) -> None:
        # the defaults are the ids a solo run has always had; a multi-run passes unique ones
        super().__init__(StrategyConfig(strategy_id=strategy_id, order_id_tag=order_id_tag))
        self.inst, self.spec, self.variant, self.trade_from, self.in_gap = inst, spec, variant, trade_from, in_gap
        self.costs, self.blocked = costs, blocked  # blocked: data-policy codes per tick (``None`` = P0)
        self.signal_bid = signal_bid  # raw bid per tick for the signal (``None`` = the bid of the tick)
        self.scale = 10**spec.digits
        self.step_value = spec.contract_size * spec.lot_step / self.scale
        self.units_per_step = round(spec.contract_size * spec.lot_step)
        self.min_steps = round_half_up(spec.lot_min / spec.lot_step)
        self.max_steps = round_half_up(spec.lot_max / spec.lot_step)
        self.k_num, self.k_den = variant.k.numerator, variant.k.denominator
        self.last = n_ticks - 1
        self.result = Log()
        self.error: BaseException | None = None
        self.finished = False  # the days still open at the end of the data have been finalised
        if any(len(r) < 6 for r in windows):
            raise ValueError("day table rows need the rollover_ms column (index 5)")
        self._days = [(str(r[0]), int(r[1]), int(r[2]), int(r[3]), int(r[5])) for r in windows]
        prev_exit = -1
        for key, t0, t1, ex, _roll in self._days:  # same validation as the reference
            if not (t0 < t1 and t1 + spec.late_ms < ex and prev_exit < t0):
                raise ValueError(f"day table row {key}: need t0 < t1, t1 + late_ms < exit and the previous exit before t0")
            prev_exit = ex
        # streaming day state
        self._p = 0  # index of the day whose window / B(t0) is being collected
        self._b0: Ref | None = None
        self._b0_done = False
        self._wn = self._wmin = self._wmax = 0
        self._wminutes = 0  # distinct UTC minutes with a window tick (A-4)
        self._wlast_minute = -1
        self._history: list[int] = []  # window ranges (points) of the finalised days that had a window tick
        self._prev: Ref | None = None  # the previous tick
        self._cur: Tick = (-1, 0, 0, 0)
        self._n = 0  # ticks delivered so far; the tick being handled is index ``_n - 1``
        # position, booked from fill events only
        self._balance = spec.start_balance
        self._pos = 0  # +1 long, -1 short, 0 flat
        self._entry_px = self._stop_px = self._steps = self._exit_ms = self._rollover_ms = 0
        self._margin = 0.0
        self._entry_booked = self._entry_ms = 0
        self._sl_px: int | None = None  # fill price of the stop, recorded when the engine fills it (before its tick)
        self._position_id: Any = None
        self._stop_order: Any = None
        self._roles: dict[str, str] = {}
        self._pending_entry: tuple[int, int, int, int, int] | None = None  # sign, distance, steps, exit_ms, rollover_ms in flight
        self._exiting = False
        self._ctx: Tick | None = None  # tick whose day processing waits for the exit fill

    # --- engine callbacks -------------------------------------------------------------------------------------
    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.inst.id)

    def on_order_rejected(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order rejected: {event}")

    def on_order_denied(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order denied: {event}")

    def on_order_modify_rejected(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order modify rejected: {event}")

    def on_order_cancel_rejected(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order cancel rejected: {event}")

    def on_quote_tick(self, tick: Any) -> None:
        if self.error is not None:
            return
        try:
            self._tick(tick)
        except Exception as exc:  # re-raised by ``run``; Nautilus would swallow it here
            self.error = exc

    def on_order_filled(self, event: Any) -> None:
        if self.error is not None:
            return
        try:
            self._filled(event)
        except Exception as exc:
            self.error = exc

    # --- decisions ------------------------------------------------------------------------------------------
    def _tick(self, tick: Any) -> None:
        k = self._n
        self._n += 1
        t = int(tick.ts_event) // 1_000_000
        b, a = round(float(tick.bid_price) * self.scale), round(float(tick.ask_price) * self.scale)
        self._cur = (k, t, b, a)
        if self._pos != 0:  # a position held at the start of this tick (the stop of this tick, if any, is already filled)
            self._monitor(k, t, b, a)
            if self._sl_px is not None:
                px, self._sl_px = self._sl_px, None
                self._book_exit(k, t, b, a, px, "SL")
            elif not self._exiting:
                if t >= self._exit_ms:
                    self._exit("TIME_EXIT")
                elif k == self.last:  # SS-33
                    self._exit("END_OF_TEST")
        if self._exiting:  # a market exit fills on this tick, after this callback: the day processing follows it
            self._ctx = (k, t, b, a)
            return
        self._post_tick((k, t, b, a))

    def _raw(self, cur: Tick) -> int:
        """The bid the signal sees on this tick: the raw bid when the run has one, else the quote's own bid."""
        return cur[2] if self.signal_bid is None else int(self.signal_bid[cur[0]])

    def _post_tick(self, cur: Tick) -> None:
        self._advance(cur)
        if cur[0] == self.last:
            self._finish(cur)
        self._prev = (cur[0], cur[1], self._raw(cur))

    def _monitor(self, k: int, t: int, b: int, a: int) -> None:
        """Risk invariant monitor: margin level <= 100 on a tick with an open position (exit-side quote, before the exit)."""
        long = self._pos > 0
        quote = b if long else a
        equity = self._balance + self._pos * (quote - self._entry_px) * self._steps * self.step_value
        if equity <= self._margin:
            self.result.events.append((k, t, "RISK_ALERT", "L" if long else "S", quote, self._stop_px, self._steps, "MARGIN_LEVEL"))

    def _exit(self, role: str) -> None:
        """Cancel the resting stop and close the position at market (long sells at bid, short buys at ask)."""
        if self._stop_order is not None and self._stop_order.is_open:
            self.cancel_order(self._stop_order)
        self._stop_order = None
        order = self.order_factory.market(self.inst.id, OrderSide.SELL if self._pos > 0 else OrderSide.BUY,
                                          Quantity.from_int(self._steps * self.units_per_step), reduce_only=True)
        self._roles[order.client_order_id.value] = role
        self._exiting = True
        self.submit_order(order, position_id=self._position_id)

    def _advance(self, cur: Tick) -> None:
        """Collect the window of the current day and finalise every day whose ``t1`` lies before this tick."""
        t, b = cur[1], self._raw(cur)
        prev = self._prev
        while self._p < len(self._days):
            _, t0, t1, _, _ = self._days[self._p]
            if not self._b0_done and t > t0:  # the first tick after t0: B(t0) is the tick before it
                self._b0, self._b0_done = prev, True
            if t1 < t:  # the first tick after t1 is this one: the entry candidate
                self._finalize(prev, cur, True)
                continue
            if t0 <= t < t1:
                self._wmin = b if self._wn == 0 else min(self._wmin, b)
                self._wmax = b if self._wn == 0 else max(self._wmax, b)
                minute = t // MINUTE_MS
                if self._wn == 0 or minute != self._wlast_minute:  # time never goes backwards: a new value is a new minute
                    self._wminutes += 1
                    self._wlast_minute = minute
                self._wn += 1
            break

    def _finish(self, cur: Tick) -> None:
        """The data has ended: the remaining days have no entry candidate; B(t) is the last tick."""
        ref: Ref = (cur[0], cur[1], self._raw(cur))
        while self._p < len(self._days):
            self._finalize(ref, cur, False)
        self.finished = True

    def _finalize(self, ref: Ref | None, ev: Tick, e_exists: bool) -> None:
        """One ``days`` row (and its ENTRY / SKIP event). ``ref``: the tick that gives ``B(t1)`` and, when it was not found
        earlier, ``B(t0)``; ``ev``: the event tick (the entry candidate, or the last tick when there is none)."""
        spec = self.spec
        key, t0, t1, ex, roll = self._days[self._p]
        late = spec.late_ms
        b0 = self._b0 if self._b0_done else ref
        b1 = ref
        ts_b0, bid0 = (b0[1], b0[2]) if b0 is not None else (-1, 0)
        ts_b1, bid1 = (b1[1], b1[2]) if b1 is not None else (-1, 0)
        stale0 = b0 is None or t0 - ts_b0 > late
        stale1 = b1 is None or t1 - ts_b1 > late
        r = bid1 - bid0 if b0 is not None and b1 is not None else 0
        warm = len(self._history) < spec.m20_days
        thin = self._wminutes < spec.min_minutes
        m20 = 0
        decision, reason = "NO_SIGNAL", ""
        if not warm:
            m20 = _median(self._history[-spec.m20_days:])
        if thin:
            reason = "THIN_WINDOW"
        elif warm:
            reason = "WARMUP_M20"
        else:
            if b0 is None or b1 is None:
                reason = "NO_B"
            elif r == 0:
                reason = "R_ZERO"
            elif abs(r) * self.k_den < self.k_num * m20:
                reason = "BELOW_K"
            else:
                decision = "SIGNAL"
        if decision == "SIGNAL":
            decision, reason = self._signal(r, m20, ev, e_exists, t0, t1, ex, roll, stale0 or stale1)
        wmin, wmax, wn = (self._wmin, self._wmax, self._wn) if self._wn > 0 else (0, 0, 0)
        self.result.days.append((key, ts_b0, ts_b1, bid0, bid1, wmin, wmax, wn, math.nan if warm else float(m20), r, decision, reason))
        if not thin:
            self._history.append(wmax - wmin)
        self._p += 1
        self._b0, self._b0_done = None, False
        self._wn = self._wmin = self._wmax = self._wminutes = 0
        self._wlast_minute = -1

    def _signal(self, r: int, m20: int, ev: Tick, e_exists: bool, t0: int, t1: int, ex: int, roll: int,
                stale: bool) -> tuple[str, str]:
        """Entry decision of a formed signal, in the reference's order; returns the ``days`` decision and reason."""
        spec = self.spec
        k, t, b, a = ev
        long = r > 0
        side = "L" if long else "S"
        fill = a if long else b
        dist = m20
        stop = fill - dist if long else fill + dist
        steps = 0
        skip = ""
        skip_stop = 0
        if k < self.trade_from:
            skip = "WARMUP_DATA"
        elif not e_exists or k >= self.last:
            skip = "LAST_TICK"
        elif self.in_gap is not None and self.in_gap(t0 - spec.late_ms - 1, t if t - t1 <= spec.late_ms else t1 + spec.late_ms):
            skip = "SKIPPED_BLOCKED:gap"  # A-2: the span ends at the entry tick (at t1 + late without one in time)
        elif stale or t - t1 > spec.late_ms:
            skip = "SKIPPED_BLOCKED:late"
        elif self.blocked is not None and int(self.blocked[k]) != 0:  # data policy (SS-35): the signal is dropped
            skip = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(self.blocked[k])]
        else:
            skip_stop = stop
            if dist < spec.cost_mult * spec.s_med:
                skip = "SKIPPED_COST"
            elif dist <= 0 or ((b <= stop) if long else (a >= stop)):  # SS-34 / SS-49: never send a stop that is in the market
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
            raise EngineRejection("entry while a position is still open: the day table does not separate the days")
        order = self.order_factory.market(self.inst.id, OrderSide.BUY if long else OrderSide.SELL, Quantity.from_int(steps * self.units_per_step))
        self._roles[order.client_order_id.value] = "ENTRY"
        self._pending_entry = (1 if long else -1, dist, steps, ex, roll)
        self.submit_order(order)
        return "ENTRY", "SIGNAL"

    # --- fills ---------------------------------------------------------------------------------------------
    def _filled(self, event: Any) -> None:
        role = self._roles.get(event.client_order_id.value)
        if role is None:
            raise EngineRejection(f"fill of an unknown order: {event}")
        px = round(float(event.last_px) * self.scale)
        units = round(float(event.last_qty))
        k, t, b, a = self._cur
        if role == "ENTRY":
            assert self._pending_entry is not None
            sign, dist, steps, ex, roll = self._pending_entry
            if units != steps * self.units_per_step:
                raise EngineRejection(f"partial or resized entry fill: {units} units for {steps} steps")
            self._pending_entry = None
            self._pos, self._entry_px, self._steps, self._exit_ms, self._position_id = sign, px, steps, ex, event.position_id
            self._rollover_ms = roll
            self._stop_px = px - dist if sign > 0 else px + dist
            self._margin = steps * self.spec.lot_step * self.spec.contract_size * px / self.scale / self.spec.leverage
            self._entry_booked = self.costs.exec_price(px, sign > 0, a - b)
            self._entry_ms = t
            self.result.events.append((k, t, "ENTRY", "L" if sign > 0 else "S", px, self._stop_px, steps, "SIGNAL"))
            self._monitor(k, t, b, a)  # the entry tick is the first tick with an open position
            stop = self.order_factory.stop_market(self.inst.id, OrderSide.SELL if sign > 0 else OrderSide.BUY, event.last_qty,
                                                  Price(self._stop_px / self.scale, self.spec.digits), reduce_only=True)
            self._roles[stop.client_order_id.value] = "SL"
            self._stop_order = stop
            self.submit_order(stop, position_id=event.position_id)
            return
        if units != self._steps * self.units_per_step:
            raise EngineRejection(f"partial exit fill: {units} units for {self._steps} steps")
        if self._pos == 0:
            raise EngineRejection(f"exit fill without an open position: {event}")
        if role == "SL":
            # the engine fills the stop BEFORE ``on_quote_tick`` of its own tick: only record it, the tick books it
            self._sl_px = px
            self._stop_order = None
            return
        # TIME_EXIT / END_OF_TEST: a market order of the tick that sent it, filled after that tick's callback
        self._book_exit(k, t, b, a, px, role)
        self._exiting = False
        ctx, self._ctx = self._ctx, None
        if ctx is not None:
            self._post_tick(ctx)

    def _book_exit(self, k: int, t: int, b: int, a: int, px: int, role: str) -> None:
        long = self._pos > 0
        if t >= self._rollover_ms and role in ("SL", "TIME_EXIT"):  # A-1: a label only, the exit rule is unchanged
            role = "SL_DATA_DEFECT" if role == "SL" else "DATA_DEFECT"
        exit_booked = self.costs.exec_price(px, not long, a - b)  # a short closes by buying
        weight, swap = self.costs.swap_for(self._pos, self._entry_ms, t, self._steps, self.step_value, self._entry_px)
        commission = self.costs.commission_usd(self._steps, self.spec.lot_step)
        self._balance += self._pos * (exit_booked - self._entry_booked) * self._steps * self.step_value + swap - commission
        self.result.costs.append((k, abs(self._entry_booked - self._entry_px), abs(exit_booked - px), weight, swap, commission))
        self.result.events.append((k, t, "EXIT", "L" if long else "S", px, self._stop_px, self._steps, role))
        self._pos = 0


def make_strategy(inst: CurrencyPair, n_ticks: int, windows: Sequence[Sequence[int | str]], variant: Variant, spec: Spec,
                  trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
                  blocked: np.ndarray | None = None, *, strategy_id: str = "F2-001", order_id_tag: str | None = None,
                  signal_bid: np.ndarray | None = None) -> F2Strategy:
    """The strategy ``run`` uses; ``n_ticks`` is the length of the tick series (the last tick is an end-of-data signal)."""
    return F2Strategy(inst, spec, variant, windows, n_ticks, trade_from, in_gap, ZERO if costs is None else costs, blocked,
                      strategy_id, order_id_tag, signal_bid)


def build_engine(spec: Spec) -> tuple[BacktestEngine, CurrencyPair]:
    """A fresh engine with one HEDGING margin venue (an account far larger than any order) and the instrument."""
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(ACCOUNT_USD, USD)])
    inst = make_instrument(spec)
    engine.add_instrument(inst)
    return engine, inst


def run(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, windows: Sequence[Sequence[int | str]], spec: Spec, variant: Variant,
        trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
        blocked: np.ndarray | None = None, chunk_ticks: int = DEFAULT_CHUNK_TICKS, *, signal_bid: np.ndarray | None = None) -> Log:
    """Same contract as ``f2_reference.run`` (including ``signal_bid``, the raw bid of A-3), executed inside a ``BacktestEngine``
    that is fed ``chunk_ticks`` ticks at a time."""
    n = len(ts_ms)
    if n == 0:
        raise ValueError("f2_nautilus.run: no ticks")
    if len(bid) != n or len(ask) != n:
        raise ValueError("f2_nautilus.run: ts_ms, bid and ask differ in length")
    if signal_bid is not None and len(signal_bid) != n:
        raise ValueError("f2_nautilus.run: signal_bid and ts_ms differ in length")
    engine, inst = build_engine(spec)
    strategy = make_strategy(inst, n, windows, variant, spec, trade_from, in_gap, costs, blocked, signal_bid=signal_bid)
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
