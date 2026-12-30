"""NR2/NR20 + Inside Bar (Smart NR) as a NautilusTrader strategy: the second implementation of the parity contract.

PARITY TOOL, NOT A BACKTEST. ``run`` has the signature and the return type of ``nr_reference.run`` and must produce the
same decision log; costs (SS-50) live in the private ledger only and no performance figure is computed or returned.

What is engine work and what is strategy work:

* the engine fills every order: the entry and the strategy exits (close-based stop, end of test) are real market orders;
  the stop (hard stop, or the emergency stop in the close-based mode) is a real stop-market order and the take-profit a
  real LIMIT order, both bound to the position, so the ENGINE triggers them: the stop fills at the triggering tick's
  price, the take-profit at its own level. Whichever protective order fills, the strategy cancels its sibling. Every
  price and quantity in the log comes from a fill event;
* the pending stop orders of the setup (box) are VIRTUAL: strategy-side state. When the trigger condition holds on a
  tick the strategy sends the entry market order;
* the strategy builds its own bars from BID ticks (no Nautilus bar aggregation), computes EMA200 and the NR(n)
  statistics with the reference's arithmetic, keeps the private balance ledger and takes every skip decision.
  No protective level ever moves in this strategy, so there is nothing to modify or to replace.

Event order inside one tick (SS-11), as measured on Nautilus 1.231 (see the tests of ``turtle_nautilus``):

* a resting stop or limit order is evaluated and filled BEFORE ``on_quote_tick`` of the same tick;
* a market order submitted inside ``on_quote_tick`` is filled on the SAME tick; its fill event arrives after
  ``on_quote_tick`` has returned.

Consequences used here: (1) the protective fill of tick ``k`` is booked (balance, position) when the strategy looks at
tick ``k``, but its log row is buffered and written after the bar-close rows of that tick, as the reference order
requires (bar close, then protective exit); (2) the bar-close stop flag of tick ``k`` is evaluated against the position
held BEFORE the protective fill (``_pos_before_stop``); (3) when a strategy exit is in flight (market order), the rest of
the tick (virtual stop orders, which are sized from the balance AFTER the exit) is run from the exit's fill callback,
still on the same tick.

Engine rejections, denials, unexpected cancellations, partial fills and orders left open at the end raise
``EngineRejection`` after the run (exceptions inside Nautilus callbacks would otherwise be swallowed).

``run`` feeds the ticks in chunks (``nautilus_feed.run_chunked``), so only ``chunk_ticks`` quote ticks exist at a time.
The strategy reads the tick arrays by index only (``ts_ms``) and keeps no per-tick list. ``make_strategy`` builds the
strategy for ``run`` and for ``nautilus_multi.run_many`` (several strategies in one engine); everything the strategy
touches is its own (its orders, its position, its private balance), see ``nautilus_multi``.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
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

from vektorix.backtest import nr_reference as nr
from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.nautilus_feed import DEFAULT_CHUNK_TICKS, run_chunked
from vektorix.backtest.tick_bars import TickBarBuilder

VENUE = Venue("SIM")
ACCOUNT_USD = 100_000_000  # large enough that the engine never refuses for its own reasons; the private ledger judges
QUOTE_SIZE = Quantity.from_int(1_000_000_000)  # far above any order, so an order is never partially filled


class EngineRejection(RuntimeError):
    """The engine refused or denied an order, or filled / left it in a way the contract does not allow."""


def make_instrument(spec: nr.Spec) -> CurrencyPair:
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


@dataclass
class _Box:
    hi: int
    lo: int
    left: int
    born: int
    allow_long: bool
    allow_short: bool
    refused: int = 0  # bit c set: this box was already refused with policy code c (logged once per box and code)


@dataclass
class _Entry:
    """The entry order in flight: everything the fill callback needs, decided before the order was sent."""

    sign: int
    stop: int
    steps: int
    tp: int
    box: tuple[int, int, int]


class NrStrategy(Strategy):  # type: ignore[misc]
    def __init__(self, inst: CurrencyPair, spec: nr.Spec, variant: nr.Variant, ts_ms: np.ndarray, frame_ms: int,
                 trade_from: int, in_gap: Callable[[int, int], bool] | None, costs: Costs | None = None,
                 blocked: np.ndarray | None = None, strategy_id: str = "NR-001", order_id_tag: str | None = None) -> None:
        # the defaults are the ids a solo run has always had; ``run_many`` passes unique ones
        super().__init__(StrategyConfig(strategy_id=strategy_id, order_id_tag=order_id_tag))
        self.inst, self.spec, self.variant, self.ts_ms, self.trade_from, self.in_gap = inst, spec, variant, ts_ms, trade_from, in_gap
        self.cm = ZERO if costs is None else costs
        self.blocked = blocked
        self.scale = 10**spec.digits
        self.step_value = spec.contract_size * spec.lot_step / self.scale
        self.units_per_step = round(spec.contract_size * spec.lot_step)
        self.last = len(ts_ms) - 1
        self.result = nr.Log()
        self.error: BaseException | None = None
        self._bars = TickBarBuilder(frame_ms)
        self._highs: list[int] = []
        self._lows: list[int] = []
        self._closes: list[int] = []
        self._r_hist: list[list[int]] = [[] for _ in range(nr.N_MAX + 1)]
        self._ema = math.nan
        self._alpha = 2.0 / (nr.EMA_LEN + 1)
        self._one_minus_alpha = 1.0 - self._alpha
        self._setup_prev = False
        self._pend: _Box | None = None
        self._last_entry_bar: int | None = None
        self._balance = spec.start_balance
        self._n = 0  # ticks delivered so far; the tick being handled is index ``_n - 1``
        self._pos = 0  # +1 long, -1 short, 0 flat: booked from fill events only
        self._pos_before_stop = 0
        self._stop_tick = -1  # index of the tick whose protective fill was booked last
        self._stop_px = self._steps = self._tp_px = 0
        self._entry_booked = self._entry_slip = self._open_ms = 0  # ledger price / slippage of the entry, UTC ms of the entry tick
        self._tick_spread = 0  # ask - bid of the tick being handled
        self._box_pos: tuple[int, int, int] = (0, 0, 0)
        self._position_id: Any = None
        self._sl_order: Any = None
        self._tp_order: Any = None
        self._roles: dict[str, str] = {}
        self._expected_cancels: set[str] = set()
        self._entry: _Entry | None = None
        self._buffered: list[tuple[int, str, int, str, int]] = []  # protective exits seen before on_quote_tick: tick, side, price, reason, pos
        self._exiting = False
        self._deferred: tuple[int, int, int] | None = None  # k, bid, ask of the tick whose step (4) waits for the exit fill
        self._want_close = False

    def check_final_state(self, engine: BacktestEngine) -> None:
        """Set ``error`` when THIS strategy ended with an open order, a position or an unbooked exit.

        Only the strategy's own orders are looked at (``strategy_id``), so other strategies in the same engine cannot
        make it fail and cannot hide a failure."""
        if self.error is None:
            left_open = [str(o.client_order_id) for o in engine.cache.orders_open(strategy_id=self.id)]
            if left_open or self._pos != 0 or self._buffered or self._entry is not None:
                self.error = EngineRejection(f"unexpected final state: open orders {left_open}, position {self._pos}")

    # --- engine callbacks -------------------------------------------------------------------------------------
    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.inst.id)

    def on_order_rejected(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order rejected: {event}")

    def on_order_denied(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"order denied: {event}")

    def on_order_canceled(self, event: Any) -> None:
        if event.client_order_id.value not in self._expected_cancels:
            self.error = self.error or EngineRejection(f"unexpected cancellation: {event}")

    def on_order_expired(self, event: Any) -> None:
        self.error = self.error or EngineRejection(f"unexpected expiry: {event}")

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

    # --- log helpers ------------------------------------------------------------------------------------------
    def _emit(self, k: int, kind: str, side: str, price: int, stop: int, steps: int, reason: str, tp: int, box: tuple[int, int, int]) -> None:
        self.result.events.append((k, int(self.ts_ms[k]), kind, side, price, stop, steps, reason, tp, box[0], box[1], box[2]))

    def _cancel_box(self, k: int, reason: str) -> None:
        assert self._pend is not None
        self._emit(k, "CANCEL", "-", 0, 0, 0, reason, 0, (self._pend.hi, self._pend.lo, self._pend.left))
        self._pend = None

    def _gap_at(self, k: int) -> bool:
        return self.in_gap is not None and k > 0 and self.in_gap(int(self.ts_ms[k - 1]), int(self.ts_ms[k]))

    def _book(self, k: int, pos: int, raw_px: int, spread: int) -> None:
        """Private ledger of a closed position (SS-50): same operation order as ``nr_reference.close_position``."""
        booked = self.cm.exec_price(raw_px, pos < 0, spread)
        weight = self.cm.swap_weight(self._open_ms, int(self.ts_ms[k]))
        swap = self.cm.swap_usd(pos, weight, self._steps, self.step_value)
        commission = self.cm.commission_usd(self._steps, self.spec.lot_step)
        self._balance += pos * (booked - self._entry_booked) * self._steps * self.step_value + swap - commission
        self.result.costs.append((k, self._entry_slip, abs(booked - raw_px), weight, swap, commission))

    # --- decisions ------------------------------------------------------------------------------------------
    def _tick(self, tick: Any) -> None:
        k = self._n
        self._n += 1
        b, a = round(float(tick.bid_price) * self.scale), round(float(tick.ask_price) * self.scale)
        self._tick_spread = a - b
        # the bar-close stop flag sees the position the reference holds when the bar closes: a protective fill of this
        # tick has already been booked by the engine, before this callback
        sig_pos = self._pos_before_stop if self._stop_tick == k else self._pos
        self._want_close = False
        if self._pend is not None and self._gap_at(k):  # (0) a box that was alive before the gap
            self._cancel_box(k, "SKIPPED_BLOCKED:gap")
        closed = self._bars.update(int(tick.ts_event) // 1_000_000, b, a)
        if closed is not None:  # (1)
            self._close_bar(k, closed, sig_pos)
        for ek, side, price, reason, epos in self._buffered:  # (2) the protective fill the engine executed before this callback
            assert ek == k
            self._book(k, epos, price, a - b)
            self._emit(k, "EXIT", side, price, self._stop_px, self._steps, reason, self._tp_px, self._box_pos)
        self._buffered.clear()
        if self._want_close and self._pos != 0 and not self._exiting:  # (3)
            self._exit("SL_CLOSE")
            self._deferred = (k, b, a)  # step (4) is sized from the balance after the exit fill
            return
        self._step4(k, b, a)
        if k == self.last and self._pos != 0 and not self._exiting:  # SS-33
            self._exit("END_OF_TEST")

    def _close_bar(self, k: int, bar: Any, pos: int) -> None:
        """Row, box creation / replacement / expiry and close-based stop flag of the bar that has just closed."""
        h, lo, c = bar.high, bar.low, bar.close
        self._highs.append(h)
        self._lows.append(lo)
        self._closes.append(c)
        t = len(self._closes) - 1
        self._ema = float(c) if t == 0 else self._alpha * c + self._one_minus_alpha * self._ema
        run_hi, run_lo = h, lo
        for n in range(nr.N_MIN, nr.N_MAX + 1):
            j = t - n + 1
            if j >= 0:
                run_hi, run_lo = max(run_hi, self._highs[j]), min(run_lo, self._lows[j])
            self._r_hist[n].append(run_hi - run_lo)
        sig: list[str] = []
        cand_mask = n_star = best_rk = box_hi = box_lo = 0
        if t >= nr.WARM_UP_BARS:
            for n in range(nr.N_MIN, nr.N_MAX + 1):
                series = self._r_hist[n]
                if series[t] < min(series[t - nr.LOOK_BACK:t]):
                    cand_mask |= 1 << n
                    rk = sum(1 for q in range(t - nr.LOOK_BACK + 1, t + 1) if series[q - 1] <= series[q])
                    if n_star == 0 or rk < best_rk:
                        n_star, best_rk = n, rk
            setup_now = n_star != 0
            is_new = setup_now and not self._setup_prev
            self._setup_prev = setup_now
            if n_star:
                box_hi, box_lo = max(self._highs[t - n_star + 1:t + 1]), min(self._lows[t - n_star + 1:t + 1])
            if is_new:
                if self._pend is not None:
                    self._cancel_box(k, "REPLACED")
                self._pend = _Box(box_hi, box_lo, t - n_star + 1, t, c > self._ema, c < self._ema)
                sides = ("L" if self._pend.allow_long else "") + ("S" if self._pend.allow_short else "")
                self._emit(k, "PENDING", sides or "-", 0, 0, 0, f"NR{n_star}", 0, (self._pend.hi, self._pend.lo, self._pend.left))
                sig += ["NEW"] + (["AL"] if self._pend.allow_long else []) + (["AS"] if self._pend.allow_short else [])
            elif setup_now:
                sig.append("SETUP")
            if self._pend is not None and self.variant.expiry is not None and t - self._pend.born >= self.variant.expiry:
                self._cancel_box(k, "EXPIRED")
        if pos != 0 and self.variant.close_stop:
            if pos > 0 and c <= self._box_pos[1]:
                self._want_close = True
                sig.append("XL")
            elif pos < 0 and c >= self._box_pos[0]:
                self._want_close = True
                sig.append("XS")
        self.result.bars.append((bar.open_ms, bar.open, h, lo, c, self._ema, cand_mask, n_star, best_rk, box_hi, box_lo, "+".join(sig)))

    def _step4(self, k: int, b: int, a: int) -> None:
        """Gap cancel of a box created on this tick, then the virtual stop orders (flat only)."""
        if self._pend is not None and self._gap_at(k):
            self._cancel_box(k, "SKIPPED_BLOCKED:gap")
        if self._pend is None or self._pos != 0 or self._exiting:
            return
        spec, box, self._pend = self.spec, self._pend, None  # a trigger consumes the box whatever happens next
        long_hit = box.allow_long and a >= box.hi
        short_hit = box.allow_short and b <= box.lo
        if not (long_hit or short_hit):
            self._pend = box
            return
        is_long = long_hit
        side = "L" if is_long else "S"
        fill = a if is_long else b
        rng = max(box.hi - box.lo, spec.tick)
        tgt = box.hi + nr.EXIT_R * rng if is_long else box.lo - nr.EXIT_R * rng
        hard = box.lo if is_long else box.hi
        emergency = box.hi - nr.EMERGENCY_BOXES * rng if is_long else box.lo + nr.EMERGENCY_BOXES * rng
        sl = emergency if self.variant.close_stop else hard
        distance = fill - sl if is_long else sl - fill
        bx = (box.hi, box.lo, box.left)
        reason = ""
        quiet = False
        if k < self.trade_from:
            reason = "WARMUP_DATA"
        elif k == self.last:
            reason = "LAST_TICK"
        elif self.blocked is not None and int(self.blocked[k]) != 0:  # SS-39: refused, the box stays pending
            code = int(self.blocked[k])
            reason = f"SKIPPED_BLOCKED:{BLOCK_REASON[code]}"
            self._pend = box
            quiet = bool(box.refused >> code & 1)  # one SKIP row per box and code; later refusals are silent
            box.refused |= 1 << code
        elif self._last_entry_bar is not None and box.left <= self._last_entry_bar + nr.OVERLAP_BLOCK_BARS:
            reason = "SKIPPED_OVERLAP"
        elif (b <= sl if is_long else a >= sl) or distance <= 0 or (fill >= tgt if is_long else fill <= tgt):  # SS-49, SS-34
            reason = "SKIPPED_BEYOND_LEVEL"
        if reason:
            if not quiet:
                self._emit(k, "SKIP", side, fill, sl, 0, reason, tgt, bx)
            return
        n_steps = math.floor(spec.risk * self._balance / (distance * self.step_value) + 1e-9)
        n_steps = min(n_steps, nr.round_half_up(spec.lot_max / spec.lot_step))
        margin = n_steps * spec.lot_step * spec.contract_size * fill / self.scale / spec.leverage
        if n_steps < nr.round_half_up(spec.lot_min / spec.lot_step):
            self._emit(k, "SKIP", side, fill, sl, n_steps, "SKIPPED_SIZE", tgt, bx)
        elif margin > self._balance:
            self._emit(k, "SKIP", side, fill, sl, n_steps, "SKIPPED_MARGIN", tgt, bx)
        else:
            order = self.order_factory.market(self.inst.id, OrderSide.BUY if is_long else OrderSide.SELL,
                                              Quantity.from_int(n_steps * self.units_per_step))
            self._roles[order.client_order_id.value] = "ENTRY"
            self._entry = _Entry(1 if is_long else -1, sl, n_steps, tgt, bx)
            self.submit_order(order)

    def _release(self, order: Any) -> None:
        """Cancel a protective order that is still alive; the cancellation is expected."""
        if order is not None:
            self._expected_cancels.add(order.client_order_id.value)
            if not order.is_closed:
                self.cancel_order(order)

    def _exit(self, role: str) -> None:
        """Cancel both protective orders and close the position at market (long sells at bid, short buys at ask)."""
        self._release(self._sl_order)
        self._release(self._tp_order)
        order = self.order_factory.market(self.inst.id, OrderSide.SELL if self._pos > 0 else OrderSide.BUY,
                                          Quantity.from_int(self._steps * self.units_per_step), reduce_only=True)
        self._roles[order.client_order_id.value] = role
        self._exiting = True
        self.submit_order(order, position_id=self._position_id)

    # --- fills ---------------------------------------------------------------------------------------------
    def _filled(self, event: Any) -> None:
        role = self._roles.get(event.client_order_id.value)
        if role is None:
            raise EngineRejection(f"fill of an unknown order: {event}")
        px = round(float(event.last_px) * self.scale)
        units = round(float(event.last_qty))
        if role == "ENTRY":
            entry = self._entry
            assert entry is not None
            if units != entry.steps * self.units_per_step:
                raise EngineRejection(f"partial or resized entry fill: {units} units for {entry.steps} steps")
            self._entry = None
            self._pos, self._steps, self._position_id = entry.sign, entry.steps, event.position_id
            k = self._n - 1
            self._entry_booked = self.cm.exec_price(px, entry.sign > 0, self._tick_spread)
            self._entry_slip, self._open_ms = abs(self._entry_booked - px), int(self.ts_ms[k])
            self._stop_px, self._tp_px, self._box_pos = entry.stop, entry.tp, entry.box
            self._last_entry_bar = len(self._closes)  # ordinal of the bar that is open now
            self._emit(k, "ENTRY", "L" if entry.sign > 0 else "S", px, entry.stop, entry.steps, "TRIGGER", entry.tp, entry.box)
            close_side = OrderSide.SELL if entry.sign > 0 else OrderSide.BUY
            sl = self.order_factory.stop_market(self.inst.id, close_side, event.last_qty, Price(entry.stop / self.scale, self.spec.digits),
                                                reduce_only=True)
            tp = self.order_factory.limit(self.inst.id, close_side, event.last_qty, Price(entry.tp / self.scale, self.spec.digits),
                                          reduce_only=True)
            self._roles[sl.client_order_id.value], self._roles[tp.client_order_id.value] = "SL", "TP"
            self._sl_order, self._tp_order = sl, tp
            self.submit_order(sl, position_id=event.position_id)
            self.submit_order(tp, position_id=event.position_id)
            return
        if units != self._steps * self.units_per_step:
            raise EngineRejection(f"partial exit fill: {units} units for {self._steps} steps")
        side = "L" if self._pos > 0 else "S"
        if role in ("SL", "TP"):
            # the engine filled a resting order BEFORE ``on_quote_tick`` of its tick, so the tick it belongs to is the NEXT one
            k = self._n
            self._pos_before_stop, self._stop_tick = self._pos, k
            reason = "TP" if role == "TP" else ("SL_EMERGENCY" if self.variant.close_stop else "SL")
            self._buffered.append((k, side, px, reason, self._pos))
            self._release(self._tp_order if role == "SL" else self._sl_order)
            self._sl_order = self._tp_order = None
            self._pos = 0
            return
        k = self._n - 1  # a strategy exit is filled on the tick that sent it
        self._book(k, self._pos, px, self._tick_spread)
        self._emit(k, "EXIT", side, px, self._stop_px, self._steps, role, self._tp_px, self._box_pos)
        self._sl_order = self._tp_order = None
        self._pos = 0
        self._exiting = False
        if self._deferred is not None:  # exit first, then the virtual stop orders sized from the new balance
            dk, b, a = self._deferred
            self._deferred = None
            self._step4(dk, b, a)


def make_strategy(inst: CurrencyPair, ts_ms: np.ndarray, frame_ms: int, spec: nr.Spec, variant: nr.Variant, trade_from: int = 0,
                  in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None, blocked: np.ndarray | None = None, *,
                  strategy_id: str = "NR-001", order_id_tag: str | None = None) -> NrStrategy:
    """The strategy ``run`` uses; ``ts_ms`` is the log clock, read by tick index."""
    return NrStrategy(inst, spec, variant, ts_ms, frame_ms, trade_from, in_gap, costs, blocked, strategy_id, order_id_tag)


def run(bar_ts: np.ndarray, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame_ms: int, spec: nr.Spec, variant: nr.Variant,
        trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: Costs | None = None,
        blocked: np.ndarray | None = None, chunk_ticks: int = DEFAULT_CHUNK_TICKS) -> nr.Log:
    """Same contract as ``nr_reference.run``, executed inside a ``BacktestEngine`` that is fed ``chunk_ticks`` ticks at a time."""
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(ACCOUNT_USD, USD)])
    inst = make_instrument(spec)
    engine.add_instrument(inst)
    strategy = make_strategy(inst, ts_ms, frame_ms, spec, variant, trade_from, in_gap, costs, blocked)
    engine.add_strategy(strategy)
    try:
        run_chunked(engine, inst, bar_ts, bid, ask, spec.digits, chunk_ticks, QUOTE_SIZE)
        strategy.check_final_state(engine)
    finally:
        engine.dispose()
    if strategy.error is not None:
        raise strategy.error
    return strategy.result
