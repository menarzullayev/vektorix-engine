"""Troika (SS section 2) as a NautilusTrader strategy: the second implementation of the parity contract.

PARITY TOOL, NOT A BACKTEST. ``run`` has the signature and the return type of ``troika_reference.run`` and must
produce the same decision log and the same cost records (SS-50: costs live in this strategy's private ledger, never in
the engine; the engine fills at raw prices); no performance figure is computed or returned.

What is engine work and what is strategy work:

* the engine fills every order: the entry and the end-of-test exit are real market orders, the stop-loss is a real
  stop-market order and the take-profit a real LIMIT order, both bound to the position (the engine, not this code,
  triggers them and fills them); every price and quantity of an ENTRY / EXIT row comes from a fill event. When one
  protective order fills, the strategy cancels its sibling;
* the break-even move is ``modify_order`` of the resting stop-market order (new trigger price = the entry fill);
* the strategy builds its own H1 bars (BID, ``bar_ts`` clock) and D1 bars (BID, ``day_ts`` clock, taken by tick
  index) from ticks, computes the ADR with the reference's arithmetic, keeps the private balance ledger and takes
  every skip decision. No Nautilus bar aggregation, no built-in indicator.

Event order inside one tick (SS-11), as measured on Nautilus 1.231 (see the tests):

* a resting stop or limit order is evaluated and filled BEFORE ``on_quote_tick`` of the same tick (the fill event
  arrives before the callback);
* a market order submitted inside ``on_quote_tick`` is filled on the SAME tick, after the callback has returned.

Consequences used here: (1) the protective fill of tick ``k`` is already booked when the strategy looks at tick ``k``,
so the signal of the bar that closes on that tick is evaluated against the position held BEFORE it
(``_pending_exit``), and the reference's log order (MODIFY, then EXIT) is restored by buffering the protective exit
until the break-even test of the same tick has run; (2) the entry fill (after the callback) is where the protective
orders are submitted, so they never see the entry tick (the reference starts the protective block one tick later).

Engine rejections, denials, modify/cancel rejections, partial fills and fills of unknown orders raise
``EngineRejection`` after the run (exceptions inside Nautilus callbacks would otherwise be swallowed).

``run`` feeds the ticks in chunks (``nautilus_feed.run_chunked``), so only ``chunk_ticks`` quote ticks exist at a time. The
strategy reads ``ts_ms``, ``day_ts`` and the spread by tick index straight from the arrays (no Python list of the whole
tick range is built). ``make_strategy`` builds the strategy for ``run`` and for ``nautilus_multi.run_many``.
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
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide
from nautilus_trader.model.identifiers import InstrumentId, Symbol
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.trading.strategy import Strategy, StrategyConfig

from vektorix.backtest import turtle_nautilus
from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.nautilus_feed import DEFAULT_CHUNK_TICKS, run_chunked
from vektorix.backtest.troika_reference import (
    ADR_D1_DAYS,
    ADR_H1_BARS,
    D1_MS,
    H1_MS,
    PATTERN_BARS,
    STEP_DIV,
    Log,
    Spec,
    Variant,
    round_half_up,
)
from vektorix.backtest.turtle_nautilus import (
    ACCOUNT_USD,
    VENUE,
    EngineRejection,
    SpreadView,
    make_ticks,
)

__all__ = ["EngineRejection", "TroikaStrategy", "make_instrument", "make_ticks", "run"]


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


class TroikaStrategy(Strategy):  # type: ignore[misc]
    def __init__(self, inst: CurrencyPair, spec: Spec, variant: Variant, ts_ms: np.ndarray, day_ts: np.ndarray, trade_from: int,
                 in_gap: Callable[[int, int], bool] | None, spread: np.ndarray | SpreadView, costs: Costs,
                 blocked: np.ndarray | None = None, strategy_id: str = "TROIKA-001", order_id_tag: str | None = None) -> None:
        # the defaults are the ids a solo run has always had; ``run_many`` passes unique ones
        super().__init__(StrategyConfig(strategy_id=strategy_id, order_id_tag=order_id_tag))
        self.inst, self.spec, self.variant, self.trade_from, self.in_gap = inst, spec, variant, trade_from, in_gap
        self.costs = costs
        self.blocked = blocked  # data-policy codes per tick (``None`` = P0)
        self.spread_l = spread  # ask - bid per tick index (the engine fills before the callback); indexed, never copied
        self.ts_l = ts_ms  # log clock by tick index
        self.day_l = day_ts  # D1 clock by tick index
        self.scale = 10**spec.digits
        self.step_value = spec.contract_size * spec.lot_step / self.scale
        self.units_per_step = round(spec.contract_size * spec.lot_step)
        self.buffer = round_half_up(spec.sl_buffer * self.scale)
        self.warm_h1 = PATTERN_BARS if variant.adr_method == "D1" else ADR_H1_BARS + PATTERN_BARS
        self.last = len(ts_ms) - 1
        self.result = Log()
        self.error: BaseException | None = None
        # bars and ADR
        self._opens: list[int] = []
        self._highs: list[int] = []
        self._lows: list[int] = []
        self._closes: list[int] = []
        self._h1_ranges: list[int] = []
        self._h1_sum = 0
        self._gap_in: list[bool] = []
        self._gap_mid: list[bool] = []
        self._d1_ranges: list[int] = []
        self._d1_sum = 0
        self._cur: list[int] | None = None
        self._cur_gap_in = self._cur_gap_mid = False
        self._cur_day: int | None = None
        self._d_hi = self._d_lo = 0
        # position state, booked from fill events only
        self._balance = spec.start_balance
        self._n = 0  # ticks delivered so far; the tick being handled is index ``_n - 1``
        self._pos = 0
        self._side = 0  # sign of the trade of the last entry; stays set until the next entry
        self._entry_px = self._stop_px = self._steps = self._tp = self._be_level = 0
        self._entry_booked = self._entry_ms = 0  # ledger price and UTC time of the entry execution
        self._be_done = False
        self._position_id: Any = None
        self._stop_order: Any = None
        self._tp_order: Any = None
        self._roles: dict[str, str] = {}
        self._pending_entry: tuple[int, int, int, int, int] | None = None  # sign, sl, tp_dist, step_dist, steps
        self._pending_exit: tuple[int, str] | None = None  # price, role of a protective fill booked before its tick
        self._exiting = False
        self._sibling: Any = None  # protective order whose partner has filled: must be closed by the next tick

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
        if self._sibling is not None:  # sibling of a filled protective order: the engine cancels it; if not, do it
            if not self._sibling.is_closed:
                self.cancel_order(self._sibling)
            self._sibling = None
        b, a = round(float(tick.bid_price) * self.scale), round(float(tick.ask_price) * self.scale)
        ts_k = int(self.ts_l[k])
        open_ms = int(tick.ts_event) // 1_000_000 // H1_MS * H1_MS
        day = int(self.day_l[k]) // D1_MS
        gap_here = self.in_gap is not None and k > 0 and self.in_gap(int(self.ts_l[k - 1]), ts_k)
        sig_pos = 1 if self._pending_exit is not None else self._pos  # the protective fill of this tick comes AFTER step 1
        want_open = 0
        contiguous = True
        adr = math.nan

        # SS-11 step 1a: a D1 bar ends at the first tick of a later day
        if self._cur_day is not None and day != self._cur_day:
            rng_d = self._d_hi - self._d_lo
            self._d1_ranges.append(rng_d)
            self._d1_sum += rng_d
            if len(self._d1_ranges) > ADR_D1_DAYS:
                self._d1_sum -= self._d1_ranges[-ADR_D1_DAYS - 1]
        if self._cur_day is None or day != self._cur_day:
            self._cur_day, self._d_hi, self._d_lo = day, b, b
        else:
            self._d_hi, self._d_lo = max(self._d_hi, b), min(self._d_lo, b)

        cur = self._cur
        new_bar = cur is None or cur[0] != open_ms
        if new_bar and cur is not None:  # SS-11 step 1b: bar ``cur`` has just closed
            adr, want_open, contiguous = self._close_bar(cur, sig_pos)
        if new_bar:
            self._cur, self._cur_gap_in, self._cur_gap_mid = [open_ms, b, b, b, b], gap_here, False
        else:
            assert cur is not None
            cur[2], cur[3], cur[4] = max(cur[2], b), min(cur[3], b), b
            self._cur_gap_mid = self._cur_gap_mid or gap_here

        # SS-11 step 2: the engine has already run stop / limit of the open position (before this callback);
        # what is left is the break-even test of the same tick and the log row of a protective exit
        self._protective(k, ts_k, b, a)
        # SS-11 step 3: entry
        if want_open and self._pos == 0:
            self._try_entry(k, ts_k, want_open, contiguous, gap_here, adr, b, a)
        if k == self.last and self._pos != 0 and not self._exiting:  # SS-33
            self._exit_at_market()

    def _close_bar(self, cur: list[int], sig_pos: int) -> tuple[float, int, bool]:
        """ADR, pattern and signal of the bar that has just closed (same arithmetic as the reference)."""
        _, o, h, lo, c = cur
        self._opens.append(o)
        self._highs.append(h)
        self._lows.append(lo)
        self._closes.append(c)
        self._gap_in.append(self._cur_gap_in)
        self._gap_mid.append(self._cur_gap_mid)
        n = len(self._closes)
        self._h1_ranges.append(h - lo)
        self._h1_sum += h - lo
        if n > ADR_H1_BARS:
            self._h1_sum -= self._h1_ranges[-ADR_H1_BARS - 1]
        d1 = self.variant.adr_method == "D1"
        have_adr = len(self._d1_ranges) >= ADR_D1_DAYS if d1 else n >= ADR_H1_BARS
        adr = math.nan
        if have_adr:
            adr = (self._d1_sum if d1 else self._h1_sum) / 8
        pattern = ""
        if n >= PATTERN_BARS:
            green = [self._closes[n - 1 - j] > self._opens[n - 1 - j] for j in range(PATTERN_BARS)]
            red = [self._closes[n - 1 - j] < self._opens[n - 1 - j] for j in range(PATTERN_BARS)]
            if green[0] and green[1] and green[2] and not green[3]:
                pattern = "L"
            elif red[0] and red[1] and red[2] and not red[3]:
                pattern = "S"
        signal = pattern if (have_adr and n >= self.warm_h1 and sig_pos == 0) else ""
        want_open = 0
        contiguous = True
        if signal:
            want_open = 1 if signal == "L" else -1
            contiguous = not self._gap_mid[n - 4] and not any(self._gap_in[j] or self._gap_mid[j] for j in range(n - 3, n))
        self.result.bars.append((cur[0], o, h, lo, c, adr, pattern, signal))
        return adr, want_open, contiguous

    def _protective(self, k: int, ts_k: int, b: int, a: int) -> None:
        holding = self._pos != 0 or self._pending_exit is not None
        s = self._side
        side = "L" if s > 0 else "S"
        if holding and not self._be_done and ((s > 0 and b >= self._be_level) or (s < 0 and a <= self._be_level)):
            self._be_done = True
            self._stop_px = self._entry_px
            self.result.events.append((k, ts_k, "MODIFY", side, b if s > 0 else a, self._stop_px, self._steps, "BREAKEVEN", self._tp))
            if self._pos != 0:  # position still open: move the resting stop-market order to the entry price
                assert self._stop_order is not None
                self.modify_order(self._stop_order, trigger_price=Price(self._stop_px / self.scale, self.spec.digits))
        if self._pending_exit is not None:
            px, role = self._pending_exit
            self._pending_exit = None
            self.result.events.append((k, ts_k, "EXIT", side, px, self._stop_px, self._steps, role, self._tp))

    def _exit_at_market(self) -> None:
        """End of test: cancel both protective orders, close the position at market (long sells at bid)."""
        for order in (self._stop_order, self._tp_order):
            if order is not None and not order.is_closed:
                self.cancel_order(order)
        order = self.order_factory.market(self.inst.id, OrderSide.SELL if self._pos > 0 else OrderSide.BUY,
                                          Quantity.from_int(self._steps * self.units_per_step), reduce_only=True)
        self._roles[order.client_order_id.value] = "END_OF_TEST"
        self._exiting = True
        self.submit_order(order, position_id=self._position_id)

    def _try_entry(self, k: int, ts_k: int, want_open: int, contiguous: bool, gap_here: bool, adr: float, b: int, a: int) -> None:
        spec, variant = self.spec, self.variant
        side = "L" if want_open > 0 else "S"
        fill = a if want_open > 0 else b
        reason = ""
        if k < self.trade_from:
            reason = "WARMUP_DATA"
        elif k == self.last:
            reason = "LAST_TICK"
        elif gap_here:
            reason = "SKIPPED_BLOCKED:gap"
        elif self.blocked is not None and int(self.blocked[k]) != 0:  # data policy (SS-35): the signal is dropped
            reason = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(self.blocked[k])]
        elif not contiguous:
            reason = "SKIPPED_CONTIGUITY"
        if reason:
            self.result.events.append((k, ts_k, "SKIP", side, fill, 0, 0, reason, 0))
            return
        n = len(self._closes)
        tp_dist = round_half_up(variant.exit_tp * adr)
        step_dist = round_half_up(adr / STEP_DIV)
        if want_open > 0:
            sl = min(self._lows[n - 3:n]) - self.buffer
            distance = fill - sl
            tp_level = fill + tp_dist
        else:
            sl = max(self._highs[n - 3:n]) + self.buffer
            distance = sl - fill
            tp_level = fill - tp_dist
        # SS-34 (fill beyond a level) and SS-49 (the stop is already reached by the exit side of the quote): the engine
        # would refuse a stop order that is already in the market, so the order is never sent
        stop_reached = b <= sl if want_open > 0 else a >= sl
        if distance <= 0 or tp_dist <= 0 or step_dist <= 0 or stop_reached:
            self.result.events.append((k, ts_k, "SKIP", side, fill, sl, 0, "SKIPPED_BEYOND_LEVEL", tp_level))
            return
        n_steps = math.floor(spec.risk * self._balance / (distance * self.step_value) + 1e-9)
        n_steps = min(n_steps, round_half_up(spec.lot_max / spec.lot_step))
        margin = n_steps * spec.lot_step * spec.contract_size * fill / self.scale / spec.leverage
        if n_steps < round_half_up(spec.lot_min / spec.lot_step):
            self.result.events.append((k, ts_k, "SKIP", side, fill, sl, n_steps, "SKIPPED_SIZE", tp_level))
        elif margin > self._balance:
            self.result.events.append((k, ts_k, "SKIP", side, fill, sl, n_steps, "SKIPPED_MARGIN", tp_level))
        else:
            order = self.order_factory.market(self.inst.id, OrderSide.BUY if want_open > 0 else OrderSide.SELL,
                                              Quantity.from_int(n_steps * self.units_per_step))
            self._roles[order.client_order_id.value] = "ENTRY"
            self._pending_entry = (want_open, sl, tp_dist, step_dist, n_steps)
            self.submit_order(order)

    # --- fills ---------------------------------------------------------------------------------------------
    def _filled(self, event: Any) -> None:
        role = self._roles.get(event.client_order_id.value)
        if role is None:
            raise EngineRejection(f"fill of an unknown order: {event}")
        px = round(float(event.last_px) * self.scale)
        units = round(float(event.last_qty))
        if role == "ENTRY":
            assert self._pending_entry is not None
            sign, sl, tp_dist, step_dist, steps = self._pending_entry
            if units != steps * self.units_per_step:
                raise EngineRejection(f"partial or resized entry fill: {units} units for {steps} steps")
            self._pending_entry = None
            self._pos = self._side = sign
            self._entry_px, self._steps, self._position_id, self._stop_px, self._be_done = px, steps, event.position_id, sl, False
            self._tp, self._be_level = px + sign * tp_dist, px + sign * step_dist
            k = self._n - 1
            self._entry_booked = self.costs.exec_price(px, sign > 0, int(self.spread_l[k]))
            self._entry_ms = int(self.ts_l[k])
            self.result.events.append((k, self._entry_ms, "ENTRY", "L" if sign > 0 else "S", px, sl, steps, "SIGNAL", self._tp))
            close_side = OrderSide.SELL if sign > 0 else OrderSide.BUY
            stop = self.order_factory.stop_market(self.inst.id, close_side, event.last_qty, Price(sl / self.scale, self.spec.digits), reduce_only=True)
            limit = self.order_factory.limit(self.inst.id, close_side, event.last_qty, Price(self._tp / self.scale, self.spec.digits), reduce_only=True)
            self._roles[stop.client_order_id.value] = "SL"
            self._roles[limit.client_order_id.value] = "TP"
            self._stop_order, self._tp_order = stop, limit
            self.submit_order(stop, position_id=event.position_id)
            self.submit_order(limit, position_id=event.position_id)
            return
        if units != self._steps * self.units_per_step:
            raise EngineRejection(f"partial exit fill: {units} units for {self._steps} steps")
        if self._pos == 0:
            raise EngineRejection(f"exit fill without an open position: {event}")
        # the engine fills a protective order BEFORE ``on_quote_tick`` of its own tick (index ``_n``); a market order
        # of the last tick is filled after the callback (index ``_n - 1``)
        kx = self._n if role in ("SL", "TP") else self._n - 1
        exit_booked = self.costs.exec_price(px, self._pos < 0, int(self.spread_l[kx]))  # a short closes by buying
        weight = self.costs.swap_weight(self._entry_ms, int(self.ts_l[kx]))
        swap = self.costs.swap_usd(self._pos, weight, self._steps, self.step_value)
        commission = self.costs.commission_usd(self._steps, self.spec.lot_step)
        self._balance += self._pos * (exit_booked - self._entry_booked) * self._steps * self.step_value + swap - commission
        self.result.costs.append((kx, abs(self._entry_booked - self._entry_px), abs(exit_booked - px), weight, swap, commission))
        if role in ("SL", "TP"):
            # booked BEFORE ``on_quote_tick`` of its own tick: the log row is written by ``_protective`` of that tick
            self._pending_exit = (px, role)
            # the engine cancels reduce-only orders of a closed position itself, but only AFTER this callback, so a
            # cancel sent here would be rejected ("not found"); the sibling is checked at the next tick instead
            self._sibling = self._tp_order if role == "SL" else self._stop_order
        else:  # END_OF_TEST: the market order fills on the tick that sent it, after its callback
            k = self._n - 1
            self.result.events.append((k, int(self.ts_l[k]), "EXIT", "L" if self._pos > 0 else "S", px, self._stop_px, self._steps, role, self._tp))
        self._pos = 0
        self._exiting = False


def make_strategy(inst: CurrencyPair, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, day_ts: np.ndarray, variant: Variant, spec: Spec,
                  trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
                  blocked: np.ndarray | None = None, *, strategy_id: str = "TROIKA-001",
                  order_id_tag: str | None = None) -> TroikaStrategy:
    """The strategy ``run`` uses; ``ts_ms`` is the log clock, ``day_ts`` the D1 clock, ``bid`` / ``ask`` give the spread by index."""
    return TroikaStrategy(inst, spec, variant, ts_ms, day_ts, trade_from, in_gap, SpreadView(bid, ask), ZERO if costs is None else costs,
                          blocked, strategy_id, order_id_tag)


def run(bar_ts: np.ndarray, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, day_ts: np.ndarray, variant: Variant, spec: Spec,
        trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
        blocked: np.ndarray | None = None, chunk_ticks: int = DEFAULT_CHUNK_TICKS) -> Log:
    """Same contract as ``troika_reference.run``, executed inside a ``BacktestEngine`` that is fed ``chunk_ticks`` ticks at a time.

    The engine is fed ticks stamped with ``bar_ts``; ``ts_ms`` (log clock) and ``day_ts`` (D1 clock) are read by tick
    index.
    """
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(ACCOUNT_USD, USD)])
    inst = make_instrument(spec)
    engine.add_instrument(inst)
    strategy = make_strategy(inst, ts_ms, bid, ask, day_ts, variant, spec, trade_from, in_gap, costs, blocked)
    engine.add_strategy(strategy)
    try:
        run_chunked(engine, inst, bar_ts, bid, ask, spec.digits, chunk_ticks, turtle_nautilus.QUOTE_SIZE)  # as ``make_ticks`` read it
    finally:
        engine.dispose()
    if strategy.error is not None:
        raise strategy.error
    return strategy.result
