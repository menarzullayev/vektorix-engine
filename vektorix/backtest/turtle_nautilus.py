"""Turtle / Donchian 20/10 as a NautilusTrader strategy: the second implementation of the parity contract.

PARITY TOOL, NOT A BACKTEST. ``run`` has the signature and the return type of ``turtle_reference.run`` and must
produce the same decision log; no performance figure is computed or returned. Costs (SS-50) are booked in the
strategy's private ledger exactly as in the reference; the engine itself fills at the raw quote prices.

What is engine work and what is strategy work:

* the engine fills every order: the entry and the exits are real market orders, the protective stop is a real
  stop-market order bound to the position (the engine, not this code, triggers it); every price and quantity in
  the log comes from a fill event;
* the strategy builds its own bars from BID ticks (no Nautilus bar aggregation), computes Donchian channels and
  Wilder ATR with the reference's arithmetic, keeps the private balance ledger and takes every skip decision.

Event order inside one tick (SS-11), as measured on Nautilus 1.231 (see the tests):

* a resting stop order is evaluated and filled BEFORE ``on_quote_tick`` of the same tick, at the tick's own price;
* a market order submitted inside ``on_quote_tick`` is filled on the SAME tick; its fill event arrives after
  ``on_quote_tick`` has returned.

Consequences used here: (1) the stop of tick ``k`` is already booked when the strategy looks at tick ``k``, so the
exit signals of the bar that closes on that tick are evaluated against the position held BEFORE the stop
(``_pos_before_stop``); (2) an entry that follows a channel exit on the same tick (reversal) is sized from the
balance AFTER the exit fill, so it is decided inside the exit's fill callback, still on the same tick.

SS-49: a stop that is already in the market on the entry tick (long ``bid <= stop``, short ``ask >= stop``) is never
sent: the entry is a ``SKIPPED_BEYOND_LEVEL`` row, so the engine cannot reject a stop for being in the market.
Engine rejections and denials still raise ``EngineRejection`` after the run (exceptions inside Nautilus callbacks
would otherwise be swallowed).

``run`` feeds the ticks in chunks (``nautilus_feed.run_chunked``), so only ``chunk_ticks`` quote ticks exist at a time. The
strategy reads the tick arrays by index only (``ts_ms`` and the spread, which is computed from ``bid`` / ``ask`` on demand:
no per-tick array is built). ``make_strategy`` builds the strategy for ``run`` and for ``nautilus_multi.run_many``.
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

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.nautilus_feed import DEFAULT_CHUNK_TICKS, run_chunked
from vektorix.backtest.tick_bars import TickBarBuilder
from vektorix.backtest.turtle_reference import (
    ATR_LEN,
    ENTRY_LEN,
    EXIT_LEN,
    SL_ATR,
    WARM_UP_BARS,
    Log,
    Spec,
    round_half_up,
)

VENUE = Venue("SIM")
ACCOUNT_USD = 100_000_000  # large enough that the engine never refuses for its own reasons; the private ledger judges
QUOTE_SIZE = Quantity.from_int(1_000_000_000)  # far above any order, so a market order is never partially filled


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


class SpreadView:
    """``ask - bid`` of a tick, by index, without materialising the difference of two arrays that may hold 30+ million ticks."""

    def __init__(self, bid: np.ndarray, ask: np.ndarray) -> None:
        self._bid, self._ask = bid, ask

    def __getitem__(self, k: int) -> int:
        return int(self._ask[k]) - int(self._bid[k])


class TurtleStrategy(Strategy):  # type: ignore[misc]
    def __init__(self, inst: CurrencyPair, spec: Spec, ts_ms: np.ndarray, frame_ms: int, trade_from: int,
                 in_gap: Callable[[int, int], bool] | None, costs: Costs, spread: np.ndarray | SpreadView,
                 blocked: np.ndarray | None = None, strategy_id: str = "TURTLE-001", order_id_tag: str | None = None) -> None:
        # the defaults are the ids a solo run has always had; ``run_many`` passes unique ones
        super().__init__(StrategyConfig(strategy_id=strategy_id, order_id_tag=order_id_tag))
        self.inst, self.spec, self.ts_ms, self.trade_from, self.in_gap = inst, spec, ts_ms, trade_from, in_gap
        self.blocked = blocked  # data-policy codes per tick (``None`` = P0)
        self.costs, self.spread = costs, spread  # spread: ask - bid in points, per tick index
        self.scale = 10**spec.digits
        self.step_value = spec.contract_size * spec.lot_step / self.scale
        self.units_per_step = round(spec.contract_size * spec.lot_step)
        self.last = len(ts_ms) - 1
        self.result = Log()
        self.error: BaseException | None = None
        self._bars = TickBarBuilder(frame_ms)
        self._highs: list[int] = []
        self._lows: list[int] = []
        self._closes: list[int] = []
        self._atr = math.nan
        self._tr_sum = 0.0
        self._balance = spec.start_balance
        self._n = 0  # ticks delivered so far; the tick being handled is index ``_n - 1``
        self._pos = 0  # +1 long, -1 short, 0 flat: booked from fill events only
        self._pos_before_stop = 0
        self._stop_tick = -1  # index of the tick whose stop fill was booked last
        self._entry_px = self._stop_px = self._steps = 0
        self._entry_booked = self._open_ms = 0  # ledger price and UTC time of the entry tick
        self._position_id: Any = None
        self._stop_order: Any = None
        self._roles: dict[str, str] = {}
        self._pending_entry: tuple[int, int, int] | None = None  # sign, distance, steps of the order in flight
        self._exiting = False
        self._deferred: tuple[int, int, int, int, int] | None = None  # k, want_open, distance_atr, bid, ask

    # --- engine callbacks -------------------------------------------------------------------------------------
    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.inst.id)

    def on_order_rejected(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order rejected: {event}")

    def on_order_denied(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order denied: {event}")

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
        # exit signals see the position the reference holds when the bar closes: the stop of this tick comes later
        sig_pos = self._pos_before_stop if self._stop_tick == k else self._pos
        want_open = want_close = 0
        frozen_atr = math.nan
        closed = self._bars.update(int(tick.ts_event) // 1_000_000, b, a)
        if closed is not None:
            frozen_atr, want_open, want_close = self._close_bar(closed, sig_pos)
            if want_open and sig_pos != 0 and not want_close:  # SS-43: signal formed with a position open, no reversal
                want_open = 0

        # SS-11 step 2 (protective stop) has already been executed by the engine, before this callback.
        if want_close and self._pos != 0 and not self._exiting:
            self._exit("CHANNEL", k)
        if want_open and (self._exiting or self._pos == 0):
            distance = round_half_up(SL_ATR * frozen_atr) if not math.isnan(frozen_atr) else 0
            if self._exiting:  # reversal: the entry is sized from the balance after the exit fill
                self._deferred = (k, want_open, distance, b, a)
            else:
                self._try_entry(k, want_open, distance, b, a)
        if k == self.last and self._pos != 0 and not self._exiting:  # SS-33
            self._exit("END_OF_TEST", k)

    def _close_bar(self, bar: Any, pos: int) -> tuple[float, int, int]:
        """Indicators and signals of the bar that has just closed (same arithmetic as the reference)."""
        h, lo, c = bar.high, bar.low, bar.close
        closes = self._closes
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
        sig: list[str] = []
        want_open = want_close = 0
        dhe = dle = dhx = dlx = 0
        if n >= ENTRY_LEN:
            dhe, dle = max(self._highs[-ENTRY_LEN:]), min(self._lows[-ENTRY_LEN:])
            dhx, dlx = max(self._highs[-EXIT_LEN:]), min(self._lows[-EXIT_LEN:])
            if n >= WARM_UP_BARS:
                if c > dhe:
                    want_open = 1
                    sig.append("L")
                elif c < dle:
                    want_open = -1
                    sig.append("S")
                if pos > 0 and c < dlx:
                    want_close = 1
                    sig.append("XL")
                elif pos < 0 and c > dhx:
                    want_close = 1
                    sig.append("XS")
        self.result.bars.append((bar.open_ms, bar.open, h, lo, c, dhe, dle, dhx, dlx, self._atr, "+".join(sig)))
        self._highs.append(h)
        self._lows.append(lo)
        self._closes.append(c)
        return self._atr, want_open, want_close

    def _exit(self, role: str, k: int) -> None:
        """Cancel the resting stop and close the position at market (long sells at bid, short buys at ask)."""
        if self._stop_order is not None and self._stop_order.is_open:
            self.cancel_order(self._stop_order)
        order = self.order_factory.market(self.inst.id, OrderSide.SELL if self._pos > 0 else OrderSide.BUY,
                                          Quantity.from_int(self._steps * self.units_per_step), reduce_only=True)
        self._roles[order.client_order_id.value] = role
        self._exiting = True
        self.submit_order(order, position_id=self._position_id)

    def _try_entry(self, k: int, want_open: int, distance: int, b: int, a: int) -> None:
        spec = self.spec
        side = "L" if want_open > 0 else "S"
        quote = a if want_open > 0 else b
        ts = int(self.ts_ms[k])
        sl = quote - distance if want_open > 0 else quote + distance
        skip_stop = 0
        reason = ""
        if k < self.trade_from:
            reason = "WARMUP_DATA"
        elif k == self.last:
            reason = "LAST_TICK"
        elif self.in_gap is not None and k > 0 and self.in_gap(int(self.ts_ms[k - 1]), ts):
            reason = "SKIPPED_BLOCKED:gap"
        elif self.blocked is not None and int(self.blocked[k]) != 0:  # data policy (SS-35): the signal is dropped
            reason = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(self.blocked[k])]
        elif distance <= 0:
            reason = "SKIPPED_BEYOND_LEVEL"
        elif (b <= sl) if want_open > 0 else (a >= sl):  # SS-49: the stop is already in the market on the entry tick
            reason = "SKIPPED_BEYOND_LEVEL"
            skip_stop = sl
        if reason:
            self.result.events.append((k, ts, "SKIP", side, quote, skip_stop, 0, reason))
            return
        n_steps = math.floor(spec.risk * self._balance / (distance * self.step_value) + 1e-9)
        n_steps = min(n_steps, round_half_up(spec.lot_max / spec.lot_step))
        margin = n_steps * spec.lot_step * spec.contract_size * quote / self.scale / spec.leverage
        if n_steps < round_half_up(spec.lot_min / spec.lot_step):
            self.result.events.append((k, ts, "SKIP", side, quote, sl, n_steps, "SKIPPED_SIZE"))
        elif margin > self._balance:
            self.result.events.append((k, ts, "SKIP", side, quote, sl, n_steps, "SKIPPED_MARGIN"))
        else:
            order = self.order_factory.market(self.inst.id, OrderSide.BUY if want_open > 0 else OrderSide.SELL,
                                              Quantity.from_int(n_steps * self.units_per_step))
            self._roles[order.client_order_id.value] = "ENTRY"
            self._pending_entry = (want_open, distance, n_steps)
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
            sign, distance, steps = self._pending_entry
            if units != steps * self.units_per_step:
                raise EngineRejection(f"partial or resized entry fill: {units} units for {steps} steps")
            self._pending_entry = None
            self._pos, self._entry_px, self._steps, self._position_id = sign, px, steps, event.position_id
            self._stop_px = px - distance if sign > 0 else px + distance
            k = self._n - 1
            self._entry_booked = self.costs.exec_price(px, sign > 0, int(self.spread[k]))
            self._open_ms = int(self.ts_ms[k])
            self.result.events.append((k, int(self.ts_ms[k]), "ENTRY", "L" if sign > 0 else "S", px, self._stop_px, steps, "SIGNAL"))
            stop = self.order_factory.stop_market(self.inst.id, OrderSide.SELL if sign > 0 else OrderSide.BUY, event.last_qty,
                                                  Price(self._stop_px / self.scale, self.spec.digits), reduce_only=True)
            self._roles[stop.client_order_id.value] = "SL"
            self._stop_order = stop
            self.submit_order(stop, position_id=event.position_id)
            return
        if units != self._steps * self.units_per_step:
            raise EngineRejection(f"partial exit fill: {units} units for {self._steps} steps")
        # the stop fills before ``on_quote_tick`` of its own tick, so the tick it belongs to is the NEXT one
        k = self._n if role == "SL" else self._n - 1
        if role == "SL":
            self._pos_before_stop, self._stop_tick = self._pos, k
            self._stop_order = None
        exit_booked = self.costs.exec_price(px, self._pos < 0, int(self.spread[k]))
        weight = self.costs.swap_weight(self._open_ms, int(self.ts_ms[k]))
        swap = self.costs.swap_usd(self._pos, weight, self._steps, self.step_value)
        commission = self.costs.commission_usd(self._steps, self.spec.lot_step)
        self._balance += self._pos * (exit_booked - self._entry_booked) * self._steps * self.step_value + swap - commission
        self.result.costs.append((k, abs(self._entry_booked - self._entry_px), abs(exit_booked - px), weight, swap, commission))
        self.result.events.append((k, int(self.ts_ms[k]), "EXIT", "L" if self._pos > 0 else "S", px, self._stop_px, self._steps, role if role != "SL" else "SL"))
        self._pos = 0
        self._exiting = False
        if self._deferred is not None:  # reversal on one tick: exit first, then the entry sized from the new balance
            dk, want_open, distance, b, a = self._deferred
            self._deferred = None
            self._try_entry(dk, want_open, distance, b, a)


def make_strategy(inst: CurrencyPair, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame_ms: int, spec: Spec, trade_from: int = 0,
                  in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None, blocked: np.ndarray | None = None, *,
                  strategy_id: str = "TURTLE-001", order_id_tag: str | None = None) -> TurtleStrategy:
    """The strategy ``run`` uses; ``ts_ms`` is the log clock, ``bid`` / ``ask`` give the spread by tick index."""
    return TurtleStrategy(inst, spec, ts_ms, frame_ms, trade_from, in_gap, ZERO if costs is None else costs, SpreadView(bid, ask), blocked,
                          strategy_id, order_id_tag)


def run(bar_ts: np.ndarray, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame_ms: int, spec: Spec, trade_from: int = 0,
        in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
        blocked: np.ndarray | None = None, chunk_ticks: int = DEFAULT_CHUNK_TICKS) -> Log:
    """Same contract as ``turtle_reference.run``, executed inside a ``BacktestEngine`` that is fed ``chunk_ticks`` ticks at a time."""
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(ACCOUNT_USD, USD)])
    inst = make_instrument(spec)
    engine.add_instrument(inst)
    strategy = make_strategy(inst, ts_ms, bid, ask, frame_ms, spec, trade_from, in_gap, costs, blocked)
    engine.add_strategy(strategy)
    try:
        run_chunked(engine, inst, bar_ts, bid, ask, spec.digits, chunk_ticks, QUOTE_SIZE)
    finally:
        engine.dispose()
    if strategy.error is not None:
        raise strategy.error
    return strategy.result
