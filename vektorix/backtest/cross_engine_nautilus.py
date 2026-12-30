"""Nautilus side of the Gate 2 cross-engine fixtures: run a fixture and record what the engine does.

Used by ``tests/integration/test_cross_engine_golden.py`` and by ``scripts/gate2_compare_mt5.py`` (the Nautilus
column of the three-way comparison). Requires the ``nautilus`` extra.
"""

from __future__ import annotations

from typing import Any

from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import DataEngineConfig, LoggingConfig
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.data import BarType, QuoteTick
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.test_kit.providers import TestInstrumentProvider
from nautilus_trader.trading.strategy import Strategy, StrategyConfig

from vektorix.backtest import cross_engine_fixtures as cx
from vektorix.backtest.tick_bars import Bar, TickBarBuilder

# Measured on Nautilus 1.231 (tests/integration/test_cross_engine_bars.py): NO combination of the DataEngineConfig
# time-bar options reproduces the reference rule of ``tick_bars`` in a backtest, because a tick stamped exactly on a
# bar boundary is always applied before the bar timer fires and so lands in the closing bar. Strategies that must
# match MT5 bars therefore build their bars from quote ticks with ``tick_bars.TickBarBuilder`` (``own_bars_ms``).
NAUTILUS_CLOSEST_BARS = {"time_bars_interval_type": "left-open", "time_bars_timestamp_on_close": True,
                         "time_bars_build_with_no_updates": False}


class Scripted(Strategy):  # type: ignore[misc]
    """Records every delivered tick and bar and executes the fixture's scripted orders with engine-native SL/TP."""

    def __init__(self, instrument: Any, fixture: cx.Fixture, bar_spec: str | None = None, own_bars_ms: int | None = None) -> None:
        super().__init__(StrategyConfig(strategy_id="GT-001"))
        self.inst = instrument
        self.fx = fixture
        self.bar_spec = bar_spec
        self.seen: list[tuple[int, int, int]] = []
        self.bars: list[tuple[int, int, int, int, int]] = []
        self.events: list[tuple[str, int]] = []
        self.own_bars: list[Bar] = []
        self.own_bar_closed_at_tick: list[int] = []
        self._builder = TickBarBuilder(own_bars_ms) if own_bars_ms else None
        self.fills: list[dict[str, Any]] = []
        self.taker_fee = 0.0
        self._roles: dict[str, str] = {}
        self._pending: dict[str, cx.Order] = {}
        self._children: dict[str, list[Any]] = {}

    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.inst.id)
        if self.bar_spec:
            self.subscribe_bars(BarType.from_str(f"{self.inst.id}-{self.bar_spec}"))

    def _pts(self, price: Any) -> int:
        points: int = round(float(price) * 10**self.fx.digits)
        return points

    def _price(self, points: int) -> Price:
        return Price(points / 10**self.fx.digits, self.fx.digits)

    def on_bar(self, bar: Any) -> None:
        ts = int(bar.ts_event) // 1_000_000
        self.events.append(("bar", ts))
        self.bars.append((ts, self._pts(bar.open), self._pts(bar.high), self._pts(bar.low), self._pts(bar.close)))

    def on_quote_tick(self, tick: Any) -> None:
        index = len(self.seen)
        ts = int(tick.ts_event) // 1_000_000
        self.events.append(("tick", ts))
        self.seen.append((ts, self._pts(tick.bid_price), self._pts(tick.ask_price)))
        if self._builder is not None:
            closed = self._builder.update(*self.seen[-1])
            if closed is not None:  # the tick that opens a new bar is the one that closes the previous bar
                self.own_bars.append(closed)
                self.own_bar_closed_at_tick.append(index)
        for order in self.fx.orders:
            if order.at == index:
                side = OrderSide.BUY if order.side == "BUY" else OrderSide.SELL
                qty = Quantity.from_int(round(order.lots * self.fx.contract_size))
                entry = self.order_factory.market(self.inst.id, side, qty)
                self._roles[entry.client_order_id.value] = "ENTRY"
                self._pending[entry.client_order_id.value] = order
                self.submit_order(entry)

    def on_order_filled(self, event: Any) -> None:
        key = event.client_order_id.value
        role = self._roles.get(key, "?")
        # Observed in Nautilus 1.231: the venue matches RESTING orders against a tick before the strategy receives
        # that tick, so an SL/TP fill arrives when len(seen) still excludes the triggering tick. A market order sent
        # from on_quote_tick fills against the tick being handled. test_fill_index_matches_tick_timestamp guards this.
        index = len(self.seen) - 1 if role == "ENTRY" else len(self.seen)
        self.fills.append({"role": role, "index": index, "ts_ms": int(event.ts_event) // 1_000_000,
                           "price": self._pts(event.last_px), "qty": float(event.last_qty), "commission": float(event.commission)})
        if role == "ENTRY":
            order = self._pending[key]
            exit_side = OrderSide.SELL if order.side == "BUY" else OrderSide.BUY
            children = []
            if order.sl is not None:
                sl = self.order_factory.stop_market(self.inst.id, exit_side, event.last_qty, self._price(order.sl), reduce_only=True)
                self._roles[sl.client_order_id.value] = "SL"
                children.append(sl)
            if order.tp is not None:
                tp = self.order_factory.limit(self.inst.id, exit_side, event.last_qty, self._price(order.tp), reduce_only=True)
                self._roles[tp.client_order_id.value] = "TP"
                children.append(tp)
            for child in children:
                self._children[child.client_order_id.value] = children
                self.submit_order(child)
        elif role in ("SL", "TP"):
            for sibling in self._children.get(key, []):
                if sibling.client_order_id.value != key and sibling.is_open:
                    self.cancel_order(sibling)


def run(fixture: cx.Fixture, bar_spec: str | None = None, bar_options: dict[str, Any] | None = None,
        own_bars_ms: int | None = None) -> Scripted:
    """Run one fixture. ``bar_spec`` e.g. ``"1-MINUTE-BID-INTERNAL"``; ``bar_options`` are DataEngineConfig fields."""
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True),
                                                        data_engine=DataEngineConfig(**(bar_options or {}))))
    venue = Venue("SIM")
    engine.add_venue(venue=venue, oms_type=OmsType.NETTING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(1_000_000, USD)])
    # USD/JPY is used only as a ready-made 3-digit instrument for the precision fixture (no orders are sent on it)
    inst = TestInstrumentProvider.default_fx_ccy("EUR/USD" if fixture.digits == 5 else "USD/JPY", venue)
    assert inst.price_precision == fixture.digits
    engine.add_instrument(inst)
    one = Quantity.from_int(10_000_000)  # top-of-book size: large enough that no fixture order is partially filled
    scale = 10**fixture.digits
    ticks = [QuoteTick(inst.id, Price(t.bid / scale, fixture.digits), Price(t.ask / scale, fixture.digits), one, one,
                       t.ts_ms * 1_000_000, t.ts_ms * 1_000_000) for t in fixture.ticks
             if t.ts_ms <= fixture.expected.get("end_ms", t.ts_ms)]  # the test range is the data range
    engine.add_data(ticks)
    strategy = Scripted(inst, fixture, bar_spec, own_bars_ms)
    engine.add_strategy(strategy)
    engine.run()
    strategy.taker_fee = float(inst.taker_fee)
    engine.dispose()
    return strategy


def results(fixture: cx.Fixture) -> dict[str, Any]:
    """What Nautilus did with one fixture, in the engine-neutral shape used by ``cross_engine_compare``."""
    s = run(fixture)
    return {"tick_count": len(s.seen), "tick_digest": cx.sequence_digest(s.seen),
            "fills": [{"role": f["role"], "ts_ms": f["ts_ms"], "price": f["price"], "lots": round(f["qty"] / fixture.contract_size, 2)}
                      for f in s.fills]}
