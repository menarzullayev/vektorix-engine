"""Breakout Targets + ATR SL / one TP as a NautilusTrader strategy: the second implementation of the parity contract.

PARITY TOOL, NOT A BACKTEST. ``run`` has the signature and the return type of ``breakout_reference.run`` and must
produce the same decision log; no performance figure is computed or returned. Costs (SS-50) live in this strategy's
private ledger only (the engine runs with zero fees): executions are booked at ``costs.exec_price`` and the swap and
commission are booked when the position closes, exactly as in the reference.

What is engine work and what is strategy work:

* the engine fills every order: the entry and the end-of-test exit are real market orders, the stop-loss is a real
  stop-market order and the take-profit a real LIMIT order, both bound to the position (the engine, not this code,
  triggers them); every price and quantity in the log comes from a fill event;
* the strategy builds its own bars from BID ticks (no Nautilus bar aggregation), computes the body WMA / EMA, the
  pivots, the boxes and the Wilder ATR with the reference's arithmetic, keeps the private balance ledger and takes
  every skip decision.

Event order inside one tick (SS-11), as measured on Nautilus 1.231 (see the tests):

* a resting stop or limit order is evaluated and filled BEFORE ``on_quote_tick`` of the same tick; the stop at the
  tick's own price, the limit at its own price (SS-38), also when the quote jumped over it;
* a market order submitted inside ``on_quote_tick`` is filled on the SAME tick; its fill event arrives after
  ``on_quote_tick`` has returned.

Consequences used here: the protective fill of tick ``k`` is already booked when the strategy looks at tick ``k``, so
the bar that closes on that tick is evaluated against the position held BEFORE the fill (``_pos_before_exit``);
the log row of a protective fill gets index ``_n`` (the tick about to be delivered), the row of a market fill
``_n - 1``. When one protective order fills, its sibling is cancelled (the order is cancelled, never modified: this
strategy has no moving level).

Engine rejections, denials, partial fills and unexpected cancellations raise ``EngineRejection`` after the run
(exceptions inside Nautilus callbacks would otherwise be swallowed).

``run`` feeds the ticks in chunks (``nautilus_feed.run_chunked``), so only ``chunk_ticks`` quote ticks exist at a time;
the strategy reads the tick arrays by index only. ``make_strategy`` builds the strategy for ``run`` and for
``nautilus_multi.run_many`` (several strategies in one engine).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import numpy as np
from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import EUR, USD
from nautilus_trader.model.data import QuoteTick
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.trading.strategy import Strategy, StrategyConfig

from vektorix.backtest.breakout_reference import (
    ATR_LEN,
    EMA_ALPHA,
    PIVOT_LEN,
    RANGE_LEN,
    SL_ATR,
    TP_MULT,
    WARM_UP_BARS,
    WMA_DEN,
    Log,
    Spec,
    Variant,
    round_half_up,
)
from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.nautilus_feed import DEFAULT_CHUNK_TICKS, run_chunked
from vektorix.backtest.tick_bars import TickBarBuilder

VENUE = Venue("SIM")
ACCOUNT_USD = 100_000_000  # large enough that the engine never refuses for its own reasons; the private ledger judges
QUOTE_SIZE = Quantity.from_int(1_000_000_000)  # far above any order, so an order is never partially filled


class EngineRejection(RuntimeError):
    """The engine refused or denied an order, or filled it in a way the contract does not allow."""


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


def make_ticks(inst: CurrencyPair, bar_ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int) -> list[QuoteTick]:
    """Quote ticks from integer point arrays, stamped with the ``bar_ts`` clock (milliseconds -> nanoseconds)."""
    scale = 10**digits
    return [QuoteTick(inst.id, Price(b / scale, digits), Price(a / scale, digits), QUOTE_SIZE, QUOTE_SIZE, t * 1_000_000, t * 1_000_000)
            for t, b, a in zip(bar_ts.tolist(), bid.tolist(), ask.tolist(), strict=True)]


class BreakoutStrategy(Strategy):  # type: ignore[misc]
    def __init__(self, inst: CurrencyPair, spec: Spec, variant: Variant, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray,
                 frame_ms: int, trade_from: int, in_gap: Callable[[int, int], bool] | None, costs: Costs,
                 blocked: np.ndarray | None = None, strategy_id: str = "BREAKOUT-001", order_id_tag: str | None = None) -> None:
        # the defaults are the ids a solo run has always had; ``run_many`` passes unique ones
        super().__init__(StrategyConfig(strategy_id=strategy_id, order_id_tag=order_id_tag))
        self.inst, self.spec, self.ts_ms, self.trade_from, self.in_gap = inst, spec, ts_ms, trade_from, in_gap
        self.blocked = blocked
        self.bid_pts, self.ask_pts, self.costs = bid, ask, costs
        self.scale = 10**spec.digits
        self.step_value = spec.contract_size * spec.lot_step / self.scale
        self.units_per_step = round(spec.contract_size * spec.lot_step)
        self.tp_mult = TP_MULT[variant.exit_target - 1]
        self.last = len(ts_ms) - 1
        self.result = Log()
        self.error: BaseException | None = None
        self._bars = TickBarBuilder(frame_ms)
        self._highs: list[int] = []
        self._lows: list[int] = []
        self._closes: list[int] = []
        self._bodies: list[int] = []
        self._atr = math.nan
        self._tr_sum = 0.0
        self._ema = math.nan
        self._v1_prev = self._v2_prev = math.nan
        self._piv_hi_idx = self._piv_hi_lvl = self._piv_lo_idx = self._piv_lo_lvl = -1
        self._boxes: list[list[int]] = []  # newest first; each box is [start, top, bot, right]
        self._wede = 0
        self._balance = spec.start_balance
        self._n = 0  # ticks delivered so far; the tick being handled is index ``_n - 1``
        self._pos = 0  # +1 long, -1 short, 0 flat: booked from fill events only
        self._pos_before_exit = 0
        self._exit_tick = -1  # index of the tick whose protective fill was booked last
        self._entry_px = self._stop_px = self._tp_px = self._steps = 0
        self._entry_booked = self._entry_k = 0  # ledger price of the entry and the tick index it was filled on
        self._position_id: Any = None
        self._sl_order: Any = None
        self._tp_order: Any = None
        self._roles: dict[str, str] = {}
        self._expected_cancels: set[str] = set()
        self._pending_entry: tuple[int, int, int] | None = None  # sign, stop level, steps of the order in flight
        self._exiting = False

    # --- engine callbacks -------------------------------------------------------------------------------------
    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.inst.id)

    def on_order_rejected(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order rejected: {event}")

    def on_order_denied(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order denied: {event}")

    def on_order_expired(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order expired: {event}")

    def on_order_canceled(self, event: Any) -> None:
        if event.client_order_id.value not in self._expected_cancels:
            self.error = self.error or EngineRejection(f"unexpected cancellation: {event}")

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
        b, a = round(float(tick.bid_price) * self.scale), round(float(tick.ask_price) * self.scale)
        # the bar that closes on this tick sees the position the reference holds then: the level fill of this tick came first
        sig_pos = self._pos_before_exit if self._exit_tick == k else self._pos
        req_side = req_sl = 0
        closed = self._bars.update(int(tick.ts_event) // 1_000_000, b, a)
        if closed is not None:
            req_side, req_sl = self._close_bar(closed, sig_pos)
        # SS-11 step 2 (stop-loss and take-profit) has already been executed by the engine, before this callback.
        if req_side and self._pos == 0 and self._pending_entry is None:
            self._try_entry(k, req_side, req_sl, b, a)
        if k == self.last and self._pos != 0 and not self._exiting:  # SS-33
            self._exit_at_market()

    def _close_bar(self, bar: Any, pos: int) -> tuple[int, int]:
        """Indicators, boxes and signal of the bar that has just closed; returns the request (side, stop level)."""
        h, lo, c, o = bar.high, bar.low, bar.close, bar.open
        highs, lows, closes, bodies = self._highs, self._lows, self._closes, self._bodies
        n = len(closes)
        if n >= 1:
            tr = max(h - lo, abs(h - closes[-1]), abs(lo - closes[-1]))
            if n < ATR_LEN:
                self._tr_sum += tr
            elif n == ATR_LEN:
                self._tr_sum += tr
                self._atr = self._tr_sum / ATR_LEN
            else:
                self._atr = (self._atr * (ATR_LEN - 1) + tr) / ATR_LEN
        highs.append(h)
        lows.append(lo)
        closes.append(c)
        bodies.append(abs(c - o))
        t = n
        nb = n + 1
        v1 = v2 = math.nan
        if nb >= RANGE_LEN:
            num = 0
            for k in range(RANGE_LEN):
                num += (RANGE_LEN - k) * bodies[nb - 1 - k]
            v1 = num / WMA_DEN
            if nb == RANGE_LEN:
                self._ema = sum(bodies) / RANGE_LEN
            else:
                self._ema = EMA_ALPHA * bodies[nb - 1] + (1.0 - EMA_ALPHA) * self._ema
            v2 = self._ema
        cross = nb > RANGE_LEN and v1 < v2 and self._v1_prev >= self._v2_prev
        self._v1_prev, self._v2_prev = v1, v2
        if t >= 2 * PIVOT_LEN:
            p, first = t - PIVOT_LEN, t - 2 * PIVOT_LEN
            if highs[p] > max(highs[first:p]) and highs[p] > max(highs[p + 1:t + 1]):
                self._piv_hi_idx, self._piv_hi_lvl = p, highs[p]
            if lows[p] < min(lows[first:p]) and lows[p] < min(lows[p + 1:t + 1]):
                self._piv_lo_idx, self._piv_lo_lvl = p, lows[p]
        boxes = self._boxes
        if boxes:
            self._wede = boxes[0][3]
        if cross and self._piv_hi_idx >= 0 and self._piv_lo_idx >= 0:
            if self._piv_hi_idx > self._piv_lo_idx:
                start, top, bot = self._piv_hi_idx, self._piv_hi_lvl, min(lows[self._piv_hi_idx + 1:t + 1])
            else:
                start, bot, top = self._piv_lo_idx, self._piv_lo_lvl, max(highs[self._piv_lo_idx + 1:t + 1])
            if bot <= c <= top and start > self._wede:
                boxes.insert(0, [start, top, bot, t])
        n_boxes = len(boxes)
        snap = (boxes[0][0], boxes[0][1], boxes[0][2]) if boxes else (-1, -1, -1)
        sig = 0
        kept: list[list[int]] = []
        for box in reversed(boxes):
            if c > box[1]:
                sig = 1
            elif c < box[2]:
                sig = -1
            else:
                box[3] = t
                kept.append(box)
        self._boxes = kept[::-1]
        request = ""
        req_side = req_sl = 0
        if sig and pos == 0 and t >= WARM_UP_BARS and not math.isnan(self._atr):
            distance = round_half_up(SL_ATR * self._atr)
            req_side = sig
            req_sl = lo - distance if sig > 0 else h + distance
            request = "L" if sig > 0 else "S"
        self.result.bars.append((bar.open_ms, o, h, lo, c, self._atr, v1, v2, int(cross), self._piv_hi_idx, self._piv_hi_lvl,
                                 self._piv_lo_idx, self._piv_lo_lvl, self._wede, n_boxes, snap[0], snap[1], snap[2],
                                 "" if not sig else ("L" if sig > 0 else "S"), request))
        return req_side, req_sl

    def _exit_at_market(self) -> None:
        """END_OF_TEST: cancel both resting levels and close the position at market (long sells at bid, short buys at ask)."""
        for order in (self._sl_order, self._tp_order):
            if order is not None and order.is_open:
                self._expected_cancels.add(order.client_order_id.value)
                self.cancel_order(order)
        order = self.order_factory.market(self.inst.id, OrderSide.SELL if self._pos > 0 else OrderSide.BUY,
                                          Quantity.from_int(self._steps * self.units_per_step), reduce_only=True)
        self._roles[order.client_order_id.value] = "END_OF_TEST"
        self._exiting = True
        self.submit_order(order, position_id=self._position_id)

    def _try_entry(self, k: int, side_sign: int, sl: int, b: int, a: int) -> None:
        spec = self.spec
        side = "L" if side_sign > 0 else "S"
        fill = a if side_sign > 0 else b
        risk_points = fill - sl if side_sign > 0 else sl - fill
        level = 0
        if risk_points > 0:
            reach = round_half_up(self.tp_mult * risk_points)
            level = fill + reach if side_sign > 0 else fill - reach
        beyond = risk_points <= 0 or (b >= level if side_sign > 0 else a <= level)
        beyond = beyond or (b <= sl if side_sign > 0 else a >= sl)  # SS-49: the stop is already in the market
        ts = int(self.ts_ms[k])
        reason = ""
        if k < self.trade_from:
            reason = "WARMUP_DATA"
        elif k == self.last:
            reason = "LAST_TICK"
        elif self.in_gap is not None and k > 0 and self.in_gap(int(self.ts_ms[k - 1]), ts):
            reason = "SKIPPED_BLOCKED:gap"
        elif self.blocked is not None and int(self.blocked[k]) != 0:  # data policy (SS-35): the request is dropped
            reason = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(self.blocked[k])]
        elif beyond:
            reason = "SKIPPED_BEYOND_LEVEL"
        if reason:
            self.result.events.append((k, ts, "SKIP", side, fill, sl, 0, reason, level))
            return
        n_steps = math.floor(spec.risk * self._balance / (risk_points * self.step_value) + 1e-9)
        n_steps = min(n_steps, round_half_up(spec.lot_max / spec.lot_step))
        margin = n_steps * spec.lot_step * spec.contract_size * fill / self.scale / spec.leverage
        if n_steps < round_half_up(spec.lot_min / spec.lot_step):
            self.result.events.append((k, ts, "SKIP", side, fill, sl, n_steps, "SKIPPED_SIZE", level))
        elif margin > self._balance:
            self.result.events.append((k, ts, "SKIP", side, fill, sl, n_steps, "SKIPPED_MARGIN", level))
        else:
            order = self.order_factory.market(self.inst.id, OrderSide.BUY if side_sign > 0 else OrderSide.SELL,
                                              Quantity.from_int(n_steps * self.units_per_step))
            self._roles[order.client_order_id.value] = "ENTRY"
            self._pending_entry = (side_sign, sl, n_steps)
            self.submit_order(order)

    def _spread(self, k: int) -> int:
        return int(self.ask_pts[k]) - int(self.bid_pts[k])

    # --- fills ---------------------------------------------------------------------------------------------
    def _filled(self, event: Any) -> None:
        role = self._roles.get(event.client_order_id.value)
        if role is None:
            raise EngineRejection(f"fill of an unknown order: {event}")
        px = round(float(event.last_px) * self.scale)
        units = round(float(event.last_qty))
        if role == "ENTRY":
            assert self._pending_entry is not None
            sign, sl, steps = self._pending_entry
            if units != steps * self.units_per_step:
                raise EngineRejection(f"partial or resized entry fill: {units} units for {steps} steps")
            self._pending_entry = None
            risk_points = px - sl if sign > 0 else sl - px
            if risk_points <= 0:
                raise EngineRejection(f"entry filled at {px}, not on the right side of the stop {sl}")
            reach = round_half_up(self.tp_mult * risk_points)
            tp = px + reach if sign > 0 else px - reach
            self._pos, self._entry_px, self._steps, self._position_id = sign, px, steps, event.position_id
            self._stop_px, self._tp_px = sl, tp
            k = self._n - 1
            self._entry_booked = self.costs.exec_price(px, sign > 0, self._spread(k))
            self._entry_k = k
            self.result.events.append((k, int(self.ts_ms[k]), "ENTRY", "L" if sign > 0 else "S", px, sl, steps, "SIGNAL", tp))
            exit_side = OrderSide.SELL if sign > 0 else OrderSide.BUY
            stop = self.order_factory.stop_market(self.inst.id, exit_side, event.last_qty, Price(sl / self.scale, self.spec.digits),
                                                  reduce_only=True)
            limit = self.order_factory.limit(self.inst.id, exit_side, event.last_qty, Price(tp / self.scale, self.spec.digits),
                                             reduce_only=True)
            self._roles[stop.client_order_id.value] = "SL"
            self._roles[limit.client_order_id.value] = "TP"
            self._sl_order, self._tp_order = stop, limit
            self.submit_order(stop, position_id=event.position_id)
            self.submit_order(limit, position_id=event.position_id)
            return
        if units != self._steps * self.units_per_step:
            raise EngineRejection(f"partial exit fill: {units} units for {self._steps} steps")
        if role in ("SL", "TP"):
            # a resting order fills before ``on_quote_tick`` of its own tick, so the tick it belongs to is the NEXT one
            k = self._n
            self._pos_before_exit, self._exit_tick = self._pos, k
            sibling = self._tp_order if role == "SL" else self._sl_order
            if sibling is not None:
                self._expected_cancels.add(sibling.client_order_id.value)
                if sibling.is_open:
                    self.cancel_order(sibling)
        else:
            k = self._n - 1
        self._sl_order = self._tp_order = None
        exit_booked = self.costs.exec_price(px, self._pos < 0, self._spread(k))  # a short exit buys
        weight = self.costs.swap_weight(int(self.ts_ms[self._entry_k]), int(self.ts_ms[k]))
        swap = self.costs.swap_usd(self._pos, weight, self._steps, self.step_value)
        commission = self.costs.commission_usd(self._steps, self.spec.lot_step)
        self._balance += self._pos * (exit_booked - self._entry_booked) * self._steps * self.step_value + swap - commission
        self.result.costs.append((k, abs(self._entry_booked - self._entry_px), abs(exit_booked - px), weight, swap, commission))
        self.result.events.append((k, int(self.ts_ms[k]), "EXIT", "L" if self._pos > 0 else "S", px, self._stop_px, self._steps, role,
                                  self._tp_px))
        self._pos = 0
        self._exiting = False


def make_strategy(inst: CurrencyPair, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame_ms: int, spec: Spec, variant: Variant,
                  trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
                  blocked: np.ndarray | None = None, *, strategy_id: str = "BREAKOUT-001",
                  order_id_tag: str | None = None) -> BreakoutStrategy:
    """The strategy ``run`` uses; ``ts_ms`` is the log clock, ``bid`` / ``ask`` are read by tick index (entry / exit spread)."""
    return BreakoutStrategy(inst, spec, variant, ts_ms, bid, ask, frame_ms, trade_from, in_gap, ZERO if costs is None else costs, blocked,
                            strategy_id, order_id_tag)


def run(bar_ts: np.ndarray, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame_ms: int, spec: Spec, variant: Variant,
        trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
        blocked: np.ndarray | None = None, chunk_ticks: int = DEFAULT_CHUNK_TICKS) -> Log:
    """Same contract as ``breakout_reference.run``, executed inside a ``BacktestEngine`` that is fed ``chunk_ticks`` ticks at a time."""
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(ACCOUNT_USD, USD)])
    inst = make_instrument(spec)
    engine.add_instrument(inst)
    strategy = make_strategy(inst, ts_ms, bid, ask, frame_ms, spec, variant, trade_from, in_gap, costs, blocked)
    engine.add_strategy(strategy)
    try:
        run_chunked(engine, inst, bar_ts, bid, ask, spec.digits, chunk_ticks, QUOTE_SIZE)
    finally:
        engine.dispose()
    if strategy.error is not None:
        raise strategy.error
    return strategy.result
