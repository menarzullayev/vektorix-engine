"""Mt5Adapter — the BrokerPort over the real MetaTrader5 terminal (P-Phase D0).

This is the anti-corruption layer that the whole architecture's central hypothesis
rests on: that the frozen BrokerPort works against a real broker. It encodes the
VEK-1 capability facts (F-A..G) and fixes the exact legacy bugs the audit found:

* **F-D / BP-1 — None ≠ flat.** ``positions_get() is None`` → UNREACHABLE (legacy
  collapsed it to ``[]`` = the phantom-closure root). ``()`` → FLAT.
* **F-A — UNKNOWN taxonomy.** ``order_send`` → None ⇒ UNKNOWN(NO_DISPATCH); retcode
  TIMEOUT(10012) ⇒ UNKNOWN(TIMEOUT); CONNECTION(10031) ⇒ UNKNOWN(CONNECTION_LOST).
  Never assumed filled/failed (legacy raised on both indistinguishably).
* **F-B — idempotency stamp.** magic + short comment_tag written onto the order.
* **F-F — filling negotiation** from ``symbol_info().filling_mode`` (legacy hardcoded
  it from config and never retried on INVALID_FILL).
* **F-G / is_close** — deals carry ``entry == DEAL_ENTRY_OUT`` ⇒ ``is_close=True``.

The MetaTrader5 module is INJECTED (not imported at module top): the production
composition root passes the real ``MetaTrader5``; tests pass a fake. So this file
imports and type-checks on Linux/CI with no MT5 installed, and the mapping logic is
tested without a live terminal. The live connection itself requires the founder's
Windows terminal + demo account (NLV-01..12).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from vektorix.core.shared_kernel import (
    BrokerDealId,
    BrokerOrderId,
    BrokerPositionId,
    Currency,
    IdempotencyKey,
    Instrument,
    Money,
    Price,
    Quantity,
    Side,
    Timestamp,
)
from vektorix.ports.broker import (
    AccountState,
    BrokerDeal,
    BrokerOrder,
    BrokerOrderState,
    BrokerPosition,
    BrokerReadResult,
    CheckResult,
    FillingMode,
    OrderRequest,
    OrderType,
    RejectReason,
    ServerTimeWindow,
    SubmitResult,
    SymbolSpec,
    UnknownReason,
)
from vektorix.ports.connection import ConnectionResult, Reachability
from vektorix.ports.market_data import Tick

from . import retcodes as rc

# MT5 symbol_info().filling_mode is a bitmask (SYMBOL_FILLING_FOK=1, _IOC=2).
_FILL_FOK = 1
_FILL_IOC = 2


def _dec(value: float | int | str) -> Decimal:
    """MT5 returns float prices/volumes — convert via str (never float→Decimal)."""
    return Decimal(str(value))


class Mt5Adapter:
    """BrokerPort backed by an injected MetaTrader5 module (or a fake, for tests)."""

    def __init__(
        self,
        mt5: Any,
        *,
        login: int,
        password: str,
        server: str,
        path: str | None = None,
        timeout_ms: int = 10_000,
        broker_utc_offset_seconds: int = 0,
    ) -> None:
        self._mt5 = mt5
        self._login = login
        self._password = password
        self._server = server
        self._path = path
        self._timeout_ms = timeout_ms
        # NLV-09: real broker-server↔UTC offset confirmed live; defaults to 0.
        self._offset = broker_utc_offset_seconds

    # ── time ────────────────────────────────────────────────────────────────
    def _now(self) -> Timestamp:
        return Timestamp(datetime.now(UTC))

    def _broker_time(self, epoch: int | float) -> Timestamp:
        # MT5 timestamps are server-local wall time as a Unix epoch (server tz, not
        # UTC) — subtract the offset to get true UTC (F-C / NLV-09).
        return Timestamp(datetime.fromtimestamp(float(epoch) - self._offset, UTC))

    # ── connection ──────────────────────────────────────────────────────────
    def connect(self) -> ConnectionResult:
        ok = self._mt5.initialize(
            path=self._path,
            login=self._login,
            password=self._password,
            server=self._server,
            timeout=self._timeout_ms,
        )
        if not ok:
            return ConnectionResult(
                Reachability.UNREACHABLE, self._now(), error=str(self._mt5.last_error())
            )
        terminal = self._mt5.terminal_info()
        if terminal is None or not terminal.connected:
            return ConnectionResult(
                Reachability.UNREACHABLE, self._now(), error="terminal not connected"
            )
        return ConnectionResult(Reachability.CONNECTED, self._now(), auth_ok=True)

    def disconnect(self) -> None:
        self._mt5.shutdown()

    def is_reachable(self) -> bool:
        terminal = self._mt5.terminal_info()
        return terminal is not None and bool(terminal.connected)

    def heartbeat(self) -> ConnectionResult:
        reach = Reachability.CONNECTED if self.is_reachable() else Reachability.UNREACHABLE
        return ConnectionResult(reach, self._now())

    # ── reads (None ≠ flat — F-D/BP-1, the legacy phantom-closure fix) ───────
    def get_account(self) -> AccountState | None:
        info = self._mt5.account_info()
        if info is None:
            return None  # UNREACHABLE — NOT an empty/flat account
        currency = Currency(info.currency)
        margin_level = _dec(info.margin_level) if info.margin_level else None
        return AccountState(
            balance=_money(info.balance, currency),
            equity=_money(info.equity, currency),
            margin=_money(info.margin, currency),
            free_margin=_money(info.margin_free, currency),
            currency=currency,
            server_time=self._now(),
            margin_level=margin_level,
        )

    def list_positions(self) -> BrokerReadResult[BrokerPosition]:
        raw = self._mt5.positions_get()
        if raw is None:  # ← F-D/BP-1: None = UNREACHABLE (legacy returned [] here)
            return BrokerReadResult.unreachable()
        return BrokerReadResult.reached([self._to_position(p) for p in raw])

    def list_orders(self) -> BrokerReadResult[BrokerOrder]:
        raw = self._mt5.orders_get()
        if raw is None:
            return BrokerReadResult.unreachable()
        return BrokerReadResult.reached([self._to_order(o) for o in raw])

    def get_deals(
        self, window: ServerTimeWindow, magic: int | None = None, comment_tag: str | None = None
    ) -> BrokerReadResult[BrokerDeal]:
        date_from = datetime.fromtimestamp(window.start.epoch_seconds + self._offset, UTC)
        date_to = datetime.fromtimestamp(window.end.epoch_seconds + self._offset, UTC)
        raw = self._mt5.history_deals_get(date_from, date_to)
        if raw is None:
            return BrokerReadResult.unreachable()
        deals = [
            self._to_deal(d)
            for d in raw
            if (magic is None or d.magic == magic)
            and (comment_tag is None or d.comment == comment_tag)
        ]
        return BrokerReadResult.reached(deals)

    def get_deals_by_ticket(
        self,
        *,
        order_ticket: BrokerOrderId | None = None,
        position_id: BrokerPositionId | None = None,
    ) -> BrokerReadResult[BrokerDeal]:
        if position_id is not None:
            raw = self._mt5.history_deals_get(position=int(position_id))
        elif order_ticket is not None:
            raw = self._mt5.history_deals_get(ticket=int(order_ticket))
        else:
            raise ValueError("get_deals_by_ticket needs order_ticket or position_id")
        if raw is None:
            return BrokerReadResult.unreachable()
        return BrokerReadResult.reached([self._to_deal(d) for d in raw])

    # ── symbol / market ─────────────────────────────────────────────────────
    def get_symbol_spec(self, instrument: Instrument) -> SymbolSpec | None:
        info = self._mt5.symbol_info(instrument.symbol)
        if info is None:
            return None
        modes = self._decode_filling(info.filling_mode)
        raw_cs = getattr(info, "trade_contract_size", None)
        return SymbolSpec(
            symbol=instrument.symbol,
            filling_modes=modes,
            contract_size=_dec(raw_cs) if raw_cs else Decimal("1"),
            digits=getattr(info, "digits", None),
            point=_dec(info.point) if getattr(info, "point", None) else None,
            volume_min=_dec(info.volume_min) if getattr(info, "volume_min", None) else None,
            volume_max=_dec(info.volume_max) if getattr(info, "volume_max", None) else None,
            volume_step=_dec(info.volume_step) if getattr(info, "volume_step", None) else None,
        )

    def get_tick(self, instrument: Instrument) -> Tick | None:
        t = self._mt5.symbol_info_tick(instrument.symbol)
        if t is None:
            return None
        return Tick(
            instrument=instrument,
            timestamp=self._broker_time(t.time),
            bid=Price(_dec(t.bid)) if t.bid else None,
            ask=Price(_dec(t.ask)) if t.ask else None,
            last=Price(_dec(t.last)) if t.last else None,
        )

    @staticmethod
    def _decode_filling(bitmask: int) -> frozenset[FillingMode]:
        modes: set[FillingMode] = set()
        if bitmask & _FILL_FOK:
            modes.add(FillingMode.FOK)
        if bitmask & _FILL_IOC:
            modes.add(FillingMode.IOC)
        if not modes:
            modes.add(FillingMode.RETURN)
        return frozenset(modes)

    # ── pre-validation + writes ─────────────────────────────────────────────
    def check_order(self, request: OrderRequest) -> CheckResult:
        mt5_request = self._build_request(request)
        result = self._mt5.order_check(mt5_request)
        if result is None:
            # order_check None = terminal UNREACHABLE at check time. NOT a passing
            # check — do not green-light a submit into a dead terminal, and do not log
            # a phantom 'check: ok'. The entry becomes a clean REJECT (nothing was
            # dispatched; submit() on a dead terminal would map to UNKNOWN anyway).
            return CheckResult(rejected=True, reason=RejectReason.OTHER)
        # A passing order_check returns retcode 0 LIVE (rc.CHECK_OK), NOT DONE(10009).
        # Conflating the two silently rejected every live order at this gate.
        if result.retcode in (rc.CHECK_OK, rc.DONE):
            return CheckResult(rejected=False)
        return CheckResult(rejected=True, reason=_reject_reason(result.retcode))

    def submit(self, request: OrderRequest) -> SubmitResult:
        result = self._mt5.order_send(self._build_request(request))
        return self._map_submit(result, request.client_key)

    def modify(
        self, position_id: BrokerPositionId, stop_loss: Price | None, take_profit: Price | None
    ) -> SubmitResult:
        req = {
            "action": self._mt5.TRADE_ACTION_SLTP,
            "position": int(position_id),
            "sl": float(stop_loss.value) if stop_loss else 0.0,
            "tp": float(take_profit.value) if take_profit else 0.0,
        }
        return self._map_submit(self._mt5.order_send(req), None)

    def cancel(self, order_ticket: BrokerOrderId) -> SubmitResult:
        req = {"action": self._mt5.TRADE_ACTION_REMOVE, "order": int(order_ticket)}
        return self._map_submit(self._mt5.order_send(req), None)

    # ── request building / result mapping ───────────────────────────────────
    def _build_request(self, request: OrderRequest) -> dict[str, Any]:
        m = self._mt5
        is_market = request.order_type is OrderType.MARKET
        req: dict[str, Any] = {
            "action": m.TRADE_ACTION_DEAL if is_market else m.TRADE_ACTION_PENDING,
            "symbol": request.instrument.symbol,
            "volume": float(request.volume.value),
            "magic": request.idempotency_tag.magic,  # F-B
            "comment": request.idempotency_tag.comment_tag,  # F-B (short, truncation-safe)
            "type_filling": self._filling_const(request),  # F-F
            "type_time": m.ORDER_TIME_GTC,
        }
        req["type"] = self._order_type_const(request.side, request.order_type)
        if is_market:
            tick = self._mt5.symbol_info_tick(request.instrument.symbol)
            req["price"] = tick.ask if request.side is Side.BUY else tick.bid
        else:
            assert request.limit_price is not None or request.stop_price is not None
            price = request.limit_price or request.stop_price
            assert price is not None
            req["price"] = float(price.value)
        if request.stop_loss is not None:
            req["sl"] = float(request.stop_loss.value)
        if request.take_profit is not None:
            req["tp"] = float(request.take_profit.value)
        if request.close_position_id is not None:
            # HEDGING close: target the exact open ticket. Without `position`, MT5
            # treats TRADE_ACTION_DEAL as a NEW opposite-side open (reversal that
            # doubles exposure) instead of closing this position.
            req["position"] = int(request.close_position_id)
        return req

    def _filling_const(self, request: OrderRequest) -> int:
        m = self._mt5
        mode = request.filling_mode
        if mode is None:  # negotiate from the symbol (F-F)
            spec = self.get_symbol_spec(request.instrument)
            # No spec = the terminal cannot describe the symbol (infra fault). Fall back
            # to RETURN — the broker's mode-of-last-resort — NOT IOC: a symbol may reject
            # IOC (live: EURUSD → retcode 10030 'Unsupported filling mode'). Guessing IOC
            # turns an infra fault into a misleading filling rejection.
            supported = spec.filling_modes if spec else frozenset({FillingMode.RETURN})
            mode = FillingMode.IOC if FillingMode.IOC in supported else next(iter(supported))
        return int(
            {
                FillingMode.IOC: m.ORDER_FILLING_IOC,
                FillingMode.FOK: m.ORDER_FILLING_FOK,
                FillingMode.RETURN: m.ORDER_FILLING_RETURN,
            }[mode]
        )

    def _order_type_const(self, side: Side, order_type: OrderType) -> int:
        m = self._mt5
        if order_type is OrderType.MARKET:
            return int(m.ORDER_TYPE_BUY if side is Side.BUY else m.ORDER_TYPE_SELL)
        if order_type is OrderType.LIMIT:
            return int(m.ORDER_TYPE_BUY_LIMIT if side is Side.BUY else m.ORDER_TYPE_SELL_LIMIT)
        return int(m.ORDER_TYPE_BUY_STOP if side is Side.BUY else m.ORDER_TYPE_SELL_STOP)

    def _map_submit(self, result: Any, client_key: IdempotencyKey | None) -> SubmitResult:
        if result is None:  # F-A: order_send None ⇒ almost-certainly-not-dispatched
            return SubmitResult.unknown(UnknownReason.NO_DISPATCH, client_key=client_key)
        retcode = result.retcode
        if retcode in (rc.DONE, rc.PLACED):
            return SubmitResult.accepted(
                client_key=client_key,
                order_ticket=BrokerOrderId(str(result.order)),
                deal_ticket=BrokerDealId(str(result.deal)) if getattr(result, "deal", 0) else None,
                broker_time=self._now(),
            )
        if retcode == rc.DONE_PARTIAL:
            return SubmitResult.partially_filled(
                client_key=client_key,
                order_ticket=BrokerOrderId(str(result.order)),
                filled_volume=Quantity(_dec(result.volume)),
            )
        if retcode in (rc.TIMEOUT, rc.CONNECTION):  # F-A: reached server, answer lost
            reason = (
                UnknownReason.TIMEOUT if retcode == rc.TIMEOUT else UnknownReason.CONNECTION_LOST
            )
            return SubmitResult.unknown(reason, client_key=client_key)
        return SubmitResult.rejected(_reject_reason(retcode), client_key=client_key)

    # ── read-model mapping ──────────────────────────────────────────────────
    def _to_position(self, p: Any) -> BrokerPosition:
        side = Side.BUY if p.type == self._mt5.POSITION_TYPE_BUY else Side.SELL
        return BrokerPosition(
            position_id=BrokerPositionId(str(p.ticket)),  # F-D: durable join key
            instrument=Instrument(p.symbol),
            side=side,
            volume=Quantity(_dec(p.volume)),
            entry_price=Price(_dec(p.price_open)),
            stop_loss=Price(_dec(p.sl)) if p.sl else None,
            take_profit=Price(_dec(p.tp)) if p.tp else None,
            magic=p.magic,
            comment=p.comment,
            client_key=IdempotencyKey(p.comment) if p.comment else None,
            broker_time=self._broker_time(p.time),
        )

    def _to_order(self, o: Any) -> BrokerOrder:
        buy_types = {
            self._mt5.ORDER_TYPE_BUY,
            self._mt5.ORDER_TYPE_BUY_LIMIT,
            self._mt5.ORDER_TYPE_BUY_STOP,
        }
        side = Side.BUY if o.type in buy_types else Side.SELL
        return BrokerOrder(
            order_ticket=BrokerOrderId(str(o.ticket)),
            instrument=Instrument(o.symbol),
            side=side,
            order_type=OrderType.MARKET,
            volume=Quantity(_dec(o.volume_current or o.volume_initial)),
            broker_order_state=BrokerOrderState.WORKING,
            magic=o.magic,
            comment=o.comment,
            client_key=IdempotencyKey(o.comment) if o.comment else None,
            broker_time=self._broker_time(o.time_setup),
        )

    def _to_deal(self, d: Any) -> BrokerDeal:
        side = Side.BUY if d.type == self._mt5.DEAL_TYPE_BUY else Side.SELL
        is_close = d.entry == self._mt5.DEAL_ENTRY_OUT  # F-G / RC-1 close confirmation
        return BrokerDeal(
            deal_ticket=BrokerDealId(str(d.ticket)),
            instrument=Instrument(d.symbol),
            side=side,
            volume=Quantity(_dec(d.volume)),
            price=Price(_dec(d.price)),
            time=self._broker_time(d.time),
            order_ticket=BrokerOrderId(str(d.order)) if d.order else None,
            position_id=BrokerPositionId(str(d.position_id)) if d.position_id else None,
            magic=d.magic,
            comment=d.comment,
            client_key=IdempotencyKey(d.comment) if d.comment else None,
            is_close=is_close,
        )


def _money(value: float | int, currency: Currency) -> Money:
    return Money(_dec(value), currency)


def _reject_reason(retcode: int) -> RejectReason:
    name = rc.reject_reason_name(retcode)
    try:
        return RejectReason[name]
    except KeyError:
        return RejectReason.OTHER
