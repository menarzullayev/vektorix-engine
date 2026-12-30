"""Several scripted order schedules in ONE Nautilus tick replay, and the same schedules replayed one by one.

Purpose: measure whether a single replay can serve many variants of one instrument, and prove that every variant
gets exactly the fills it gets when it runs alone. The schedules are scripted orders (as in the Gate 2 fixtures),
NOT strategies: a market order at a fixed tick index with a symmetric stop-loss and take-profit.

Independence model of the combined run: one venue, one account, ``OmsType.HEDGING``. Each variant is its own
Nautilus strategy; every entry opens its own position and the exit orders are bound to that position id, so one
variant never reduces another variant's position. The ACCOUNT is shared: balance and margin are common. That is
harmless only while margin never binds and nothing sizes orders from the account equity; a variant that needs its
own equity must keep its own ledger. ``fills_digest`` compares the two modes fill by fill.

Financial independence (``Ledger``): a variant may keep a private ledger - its own starting equity, realised PnL,
used margin and equity curve - and size every order from that ledger only. Nothing is read from the shared account.
A variant whose private margin would be exceeded skips the order itself.

Measured (Nautilus 1.231, this venue configuration, see tests): the engine does not reject or deny orders that the
shared margin account could never carry (60-70 lots on 1 000 USD are filled). The shared account therefore never
binds, and it is not a margin model: margin, margin call and stop-out exist only in the private ledger. Why the
engine behaves this way was not read from its source - treat it as an observation of this configuration only.
``VariantResult.rejected`` is still reported and must stay 0.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any

import numpy as np
from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.data import QuoteTick
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.test_kit.providers import TestInstrumentProvider
from nautilus_trader.trading.strategy import Strategy, StrategyConfig

CONTRACT = 100_000
LOT_STEP_UNITS = 1_000  # 0.01 lot


@dataclass(frozen=True)
class Ledger:
    """Private money of one variant. Sizing: risk_fraction of the variant's OWN equity over the stop distance."""

    start_equity: float = 10_000.0
    risk_fraction: float = 0.01
    leverage: float = 100.0
    stop_out_level: float = 0.0  # margin level in percent at or below which every position of the variant is closed


@dataclass
class VariantResult:
    fills: list[tuple[str, int, int, float]]
    equity_curve: list[tuple[int, float]]
    final_equity: float
    rejected: int
    skipped: int  # all skipped orders: too small, or not enough free margin
    skipped_margin: int = 0  # of those: free margin of the private ledger was not enough at entry
    min_margin_level: float | None = None  # lowest (equity + floating) / used margin, percent; None = never in a position
    stopped_out: bool = False  # the private ledger hit the stop-out level; the variant sends no orders after that


@dataclass(frozen=True)
class ScriptedOrder:
    at: int  # tick index, 0-based
    side: str  # "BUY" | "SELL"
    lots: float
    sl: int  # points
    tp: int  # points


def make_variants(bid: np.ndarray, ask: np.ndarray, count: int, orders_per_variant: int = 8) -> list[list[ScriptedOrder]]:
    """Deterministic schedules: variant v sends its orders a little later and with other stop distances than v-1."""
    n = len(bid)
    out = []
    for v in range(count):
        orders = []
        for j in range(orders_per_variant):
            at = min(n - 2, int(n * (j + 1) / (orders_per_variant + 2)) + 37 * v)
            side = "BUY" if (j + v) % 2 == 0 else "SELL"
            sign = 1 if side == "BUY" else -1
            price = int(ask[at] if side == "BUY" else bid[at])
            distance = max(50, (3 + v % 5) * int(ask[at] - bid[at]))
            orders.append(ScriptedOrder(at, side, 0.10, price - sign * distance, price + sign * distance))
        out.append(orders)
    return out


class LightScripted(Strategy):  # type: ignore[misc]
    """Sends the scripted orders of one variant; keeps only a tick counter and its own fills."""

    def __init__(self, instrument: Any, digits: int, variant: int, orders: list[ScriptedOrder], ledger: Ledger | None = None) -> None:
        super().__init__(StrategyConfig(strategy_id=f"MR-{variant:03d}"))
        self.inst = instrument
        self.scale = 10**digits
        self.digits = digits
        self.by_index: dict[int, list[ScriptedOrder]] = {}
        for o in orders:
            self.by_index.setdefault(o.at, []).append(o)
        self.count = 0
        self.fills: list[tuple[str, int, int, float]] = []
        self._roles: dict[str, str] = {}
        self._pending: dict[str, ScriptedOrder] = {}
        self._siblings: dict[str, list[Any]] = {}
        self.ledger = ledger
        self.equity = ledger.start_equity if ledger else 0.0
        self.used_margin = 0.0
        self.equity_curve: list[tuple[int, float]] = []
        self.rejected = 0
        self.skipped = 0
        self.skipped_margin = 0
        self.min_margin_level: float | None = None
        self.stopped_out = False
        self._open: dict[str, tuple[int, float, float, float]] = {}  # position id -> sign, entry price, quantity, margin
        self._children: dict[str, list[Any]] = {}  # position id -> its SL and TP orders
        self._position_ids: dict[str, Any] = {}

    def _units(self, order: ScriptedOrder, tick: Any) -> int:
        """Order size in units: the scripted lot, or the private-ledger size (0 = skip)."""
        if self.ledger is None:
            return round(order.lots * CONTRACT)
        price = float(tick.ask_price if order.side == "BUY" else tick.bid_price)
        distance = abs(price - order.sl / self.scale)
        if distance <= 0 or self.equity <= 0:
            return 0
        units = int(self.equity * self.ledger.risk_fraction / distance / LOT_STEP_UNITS) * LOT_STEP_UNITS
        if units < LOT_STEP_UNITS:
            return 0
        margin = units * price / self.ledger.leverage
        if margin > self.equity + self._floating(tick) - self.used_margin:  # free margin, marked to this tick
            self.skipped_margin += 1
            return 0
        return units

    def _floating(self, tick: Any) -> float:
        """Unrealised result of the variant's open positions: longs close at bid, shorts at ask."""
        if not self._open:
            return 0.0
        bid, ask = float(tick.bid_price), float(tick.ask_price)
        return sum(sign * ((bid if sign > 0 else ask) - entry) * qty for sign, entry, qty, _ in self._open.values())

    def _margin_watch(self, tick: Any) -> None:
        """Track the lowest margin level; at the stop-out level close everything this variant holds."""
        if self.ledger is None or not self._open or self.used_margin <= 0:
            return
        level = 100.0 * (self.equity + self._floating(tick)) / self.used_margin
        if self.min_margin_level is None or level < self.min_margin_level:
            self.min_margin_level = level
        if level > self.ledger.stop_out_level or self.stopped_out:
            return
        self.stopped_out = True
        for pid, (sign, _, qty, _) in list(self._open.items()):
            for child in self._children.get(pid, []):
                if child.is_open:
                    self.cancel_order(child)
            close = self.order_factory.market(self.inst.id, OrderSide.SELL if sign > 0 else OrderSide.BUY, Quantity.from_int(int(qty)),
                                              reduce_only=True)
            self._roles[close.client_order_id.value] = "STOP_OUT"
            self.submit_order(close, position_id=self._position_ids[pid])

    def on_order_rejected(self, event: Any) -> None:
        self.rejected += 1

    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.inst.id)

    def on_quote_tick(self, tick: Any) -> None:
        due = self.by_index.get(self.count)
        self.count += 1
        self._margin_watch(tick)
        if due and not self.stopped_out:
            for order in due:
                side = OrderSide.BUY if order.side == "BUY" else OrderSide.SELL
                units = self._units(order, tick)
                if units == 0:
                    self.skipped += 1
                    continue
                entry = self.order_factory.market(self.inst.id, side, Quantity.from_int(units))
                self._roles[entry.client_order_id.value] = "ENTRY"
                self._pending[entry.client_order_id.value] = order
                self.submit_order(entry)

    def on_order_filled(self, event: Any) -> None:
        key = event.client_order_id.value
        role = self._roles.get(key, "?")
        self.fills.append((role, int(event.ts_event) // 1_000_000, round(float(event.last_px) * self.scale), float(event.last_qty)))
        if self.ledger is not None and event.position_id is not None:
            pid = event.position_id.value
            px, qty = float(event.last_px), float(event.last_qty)
            if role == "ENTRY":
                margin = qty * px / self.ledger.leverage
                self._open[pid] = (1 if event.order_side == OrderSide.BUY else -1, px, qty, margin)
                self._position_ids[pid] = event.position_id
                self.used_margin += margin
            elif pid in self._open:
                sign, entry_px, entry_qty, margin = self._open.pop(pid)
                self.equity += sign * (px - entry_px) * entry_qty  # quote currency is the account currency
                self.used_margin -= margin
                self.equity_curve.append((int(event.ts_event) // 1_000_000, round(self.equity, 6)))
        if role == "ENTRY":
            order = self._pending[key]
            exit_side = OrderSide.SELL if order.side == "BUY" else OrderSide.BUY
            sl = self.order_factory.stop_market(self.inst.id, exit_side, event.last_qty, Price(order.sl / self.scale, self.digits), reduce_only=True)
            tp = self.order_factory.limit(self.inst.id, exit_side, event.last_qty, Price(order.tp / self.scale, self.digits), reduce_only=True)
            for child, name in ((sl, "SL"), (tp, "TP")):
                self._roles[child.client_order_id.value] = name
                self._siblings[child.client_order_id.value] = [sl, tp]
                if self.stopped_out:
                    continue  # an entry that fills after the stop-out gets no exits; it is closed below
                self.submit_order(child, position_id=event.position_id)  # bind the exit to THIS variant's position
            if event.position_id is not None:
                self._children[event.position_id.value] = [sl, tp]
        elif role in ("SL", "TP"):
            for sibling in self._siblings.get(key, []):
                if sibling.client_order_id.value != key and sibling.is_open:
                    self.cancel_order(sibling)


def build_ticks(inst: Any, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int) -> list[QuoteTick]:
    one = Quantity.from_int(10_000_000)
    scale = 10**digits
    return [QuoteTick(inst.id, Price(b / scale, digits), Price(a / scale, digits), one, one, t * 1_000_000, t * 1_000_000)
            for t, b, a in zip(ts_ms.tolist(), bid.tolist(), ask.tolist(), strict=True)]


def replay_detailed(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int, variants: dict[int, list[ScriptedOrder]],
                    ledgers: dict[int, Ledger] | None = None, account_usd: int = 100_000_000) -> tuple[dict[int, VariantResult], dict[str, float]]:
    """One engine, one pass over the ticks, one LightScripted per entry of ``variants``; optional private ledgers."""
    t0 = time.perf_counter()
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    venue = Venue("SIM")
    engine.add_venue(venue=venue, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(account_usd, USD)])
    inst = TestInstrumentProvider.default_fx_ccy("EUR/USD", venue)
    assert inst.price_precision == digits, "only 5-digit instruments in this prototype"
    engine.add_instrument(inst)
    engine.add_data(build_ticks(inst, ts_ms, bid, ask, digits))
    strategies = {v: LightScripted(inst, digits, v, orders, (ledgers or {}).get(v)) for v, orders in variants.items()}
    for s in strategies.values():
        engine.add_strategy(s)
    t1 = time.perf_counter()
    engine.run()
    t2 = time.perf_counter()
    out = {v: VariantResult(list(s.fills), list(s.equity_curve), s.equity, s.rejected, s.skipped, s.skipped_margin, s.min_margin_level,
                            s.stopped_out) for v, s in strategies.items()}
    engine.dispose()
    return out, {"build_s": t1 - t0, "run_s": t2 - t1}


def replay_fills(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int, variants: dict[int, list[ScriptedOrder]]) -> tuple[dict[int, list[tuple[str, int, int, float]]], dict[str, float]]:
    """Fills only (scripted lot sizes, no private ledgers)."""
    res, timing = replay_detailed(ts_ms, bid, ask, digits, variants)
    return {v: r.fills for v, r in res.items()}, timing


def run_combined(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int, variants: list[list[ScriptedOrder]]) -> tuple[dict[int, list[tuple[str, int, int, float]]], dict[str, float]]:
    return replay_fills(ts_ms, bid, ask, digits, dict(enumerate(variants)))


def run_solo(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int, variants: list[list[ScriptedOrder]]) -> tuple[dict[int, list[tuple[str, int, int, float]]], dict[str, float]]:
    """The reference: every variant in its own engine and its own pass over the ticks."""
    fills: dict[int, list[tuple[str, int, int, float]]] = {}
    total = {"build_s": 0.0, "run_s": 0.0}
    for v, orders in enumerate(variants):
        f, t = replay_fills(ts_ms, bid, ask, digits, {v: orders})
        fills.update(f)
        total = {k: total[k] + t[k] for k in total}
    return fills, total


def fills_digest(fills: dict[int, list[tuple[str, int, int, float]]]) -> str:
    return hashlib.sha256(json.dumps({str(k): fills[k] for k in sorted(fills)}).encode()).hexdigest()[:16]
