from __future__ import annotations

from datetime import datetime
from typing import Any

import MetaTrader5 as mt5

from scalp.brokers.base import (
    AccountInfo,
    Broker,
    OrderRequest,
    OrderResult,
    OrderSide,
    OrderType,
    Position,
)
from scalp.brokers.reconnect import ReconnectPolicy
from scalp.brokers.symbols import SymbolResolver
from scalp.config.models import BrokerConfig
from scalp.config.secrets import Secrets
from scalp.core.clock import Clock
from scalp.core.events import Bar, Tick, Timeframe
from scalp.core.exceptions import ConnectionError as ScalpConnectionError
from scalp.core.exceptions import OrderError, SymbolNotFoundError
from scalp.monitoring.logger import get_logger

_log = get_logger("broker")


_TIMEFRAME_MAP: dict[Timeframe, int] = {
    Timeframe.M1: mt5.TIMEFRAME_M1,
    Timeframe.M5: mt5.TIMEFRAME_M5,
    Timeframe.M15: mt5.TIMEFRAME_M15,
    Timeframe.H1: mt5.TIMEFRAME_H1,
    Timeframe.H4: mt5.TIMEFRAME_H4,
    Timeframe.D1: mt5.TIMEFRAME_D1,
    Timeframe.W1: mt5.TIMEFRAME_W1,
}

_FILLING_MAP: dict[str, int] = {
    "IOC": mt5.ORDER_FILLING_IOC,
    "FOK": mt5.ORDER_FILLING_FOK,
    "RETURN": mt5.ORDER_FILLING_RETURN,
}


class MT5Broker(Broker):
    def __init__(
        self,
        cfg: BrokerConfig,
        secrets: Secrets,
        resolver: SymbolResolver,
        clock: Clock,
    ) -> None:
        self._cfg = cfg
        self._secrets = secrets
        self._resolver = resolver
        self._clock = clock
        self._reconnect = ReconnectPolicy(cfg.reconnect)
        self._connected = False

    def connect(self) -> None:
        _log.info("Connecting to MT5 | login={} | server={}", self._secrets.mt5_login, self._secrets.mt5_server)
        ok = mt5.initialize(
            path=self._secrets.mt5_path,
            login=self._secrets.mt5_login,
            password=self._secrets.mt5_password.get_secret_value(),
            server=self._secrets.mt5_server,
            timeout=self._cfg.connection.timeout_ms,
        )
        if not ok:
            err = mt5.last_error()
            raise ScalpConnectionError(f"mt5.initialize failed: {err}")

        terminal = mt5.terminal_info()
        if terminal is None or not terminal.connected:
            raise ScalpConnectionError(f"Terminal not connected: {terminal}")

        account = mt5.account_info()
        if account is None:
            raise ScalpConnectionError("account_info returned None after init")

        self._connected = True
        _log.info(
            "MT5 connected | balance={} | currency={} | server={}",
            account.balance,
            account.currency,
            account.server,
        )

    def disconnect(self) -> None:
        if self._connected:
            mt5.shutdown()
            self._connected = False
            _log.info("MT5 disconnected")

    def is_connected(self) -> bool:
        if not self._connected:
            return False
        terminal = mt5.terminal_info()
        return terminal is not None and terminal.connected

    def account_info(self) -> AccountInfo:
        info = mt5.account_info()
        if info is None:
            raise ScalpConnectionError("account_info returned None")
        return AccountInfo(
            login=info.login,
            balance=info.balance,
            equity=info.equity,
            margin=info.margin,
            margin_free=info.margin_free,
            margin_level=info.margin_level,
            currency=info.currency,
            leverage=info.leverage,
            server=info.server,
        )

    def symbol_info(self, symbol: str) -> dict[str, Any]:
        broker_symbol = self._resolver.broker_symbol(symbol)
        info = mt5.symbol_info(broker_symbol)
        if info is None:
            raise SymbolNotFoundError(f"Symbol info not available: {broker_symbol}")
        return info._asdict()

    def select_symbol(self, symbol: str) -> bool:
        broker_symbol = self._resolver.broker_symbol(symbol)
        if self._try_select(broker_symbol):
            return True
        for candidate in self._fallback_candidates(symbol):
            if candidate == broker_symbol:
                continue
            if self._try_select(candidate):
                _log.warning(
                    "Symbol fallback: configured '{}' not available, using '{}'. "
                    "Update config/symbols.yaml to make this permanent.",
                    broker_symbol,
                    candidate,
                )
                self._resolver._map.xauusd = self._resolver._map.xauusd.model_copy(
                    update={"broker_symbol": candidate}
                )
                return True
        err = mt5.last_error()
        raise SymbolNotFoundError(
            f"symbol_select failed for '{broker_symbol}' and all fallbacks "
            f"({self._fallback_candidates(symbol)}): {err}"
        )

    def _try_select(self, broker_symbol: str) -> bool:
        try:
            ok = mt5.symbol_select(broker_symbol, True)
        except Exception:
            return False
        if not ok:
            return False
        info = mt5.symbol_info(broker_symbol)
        return info is not None

    @staticmethod
    def _fallback_candidates(logical: str) -> list[str]:
        key = logical.lower()
        if key == "xauusd":
            return ["XAUUSD", "XAUUSDm", "XAUUSDc", "GOLD", "GOLDm", "XAUUSD.", "XAU/USD"]
        if key == "dxy":
            return ["USDX", "DXY", "USDX.", "DOLLARINDEX"]
        if key == "us10y":
            return ["US10Y", "US10YT", "USTREAS10"]
        return []

    def last_tick(self, symbol: str) -> Tick | None:
        broker_symbol = self._resolver.broker_symbol(symbol)
        t = mt5.symbol_info_tick(broker_symbol)
        if t is None:
            return None
        ts_utc = self._clock.from_unix_broker(t.time)
        return Tick(
            time=ts_utc,
            bid=t.bid,
            ask=t.ask,
            last=t.last,
            volume=t.volume,
        )

    def copy_rates(self, symbol: str, timeframe: Timeframe, count: int) -> list[Bar]:
        broker_symbol = self._resolver.broker_symbol(symbol)
        mt5_tf = _TIMEFRAME_MAP[timeframe]
        rates = mt5.copy_rates_from_pos(broker_symbol, mt5_tf, 0, count)
        if rates is None or len(rates) == 0:
            err = mt5.last_error()
            _log.warning(
                "copy_rates_from_pos returned empty for {} {}: {}",
                broker_symbol,
                timeframe.value,
                err,
            )
            return []
        return [self._row_to_bar(r) for r in rates]

    def copy_rates_from(
        self, symbol: str, timeframe: Timeframe, start: datetime, count: int
    ) -> list[Bar]:
        broker_symbol = self._resolver.broker_symbol(symbol)
        mt5_tf = _TIMEFRAME_MAP[timeframe]
        start_broker = self._clock.utc_to_broker(start)
        rates = mt5.copy_rates_from(broker_symbol, mt5_tf, start_broker, count)
        if rates is None or len(rates) == 0:
            return []
        return [self._row_to_bar(r) for r in rates]

    def _row_to_bar(self, row: Any) -> Bar:
        return Bar(
            time=self._clock.from_unix_broker(row["time"]),
            open=float(row["open"]),
            high=float(row["high"]),
            low=float(row["low"]),
            close=float(row["close"]),
            tick_volume=int(row["tick_volume"]),
            real_volume=int(row.get("real_volume", 0)) if hasattr(row, "get") else int(
                row["real_volume"]
            )
            if "real_volume" in row.dtype.names
            else 0,
            spread=int(row.get("spread", 0)) if hasattr(row, "get") else int(row["spread"])
            if "spread" in row.dtype.names
            else 0,
        )

    def positions(self, magic: int | None = None) -> list[Position]:
        positions = mt5.positions_get()
        if positions is None:
            return []
        result: list[Position] = []
        for p in positions:
            if magic is not None and p.magic != magic:
                continue
            side = OrderSide.BUY if p.type == mt5.POSITION_TYPE_BUY else OrderSide.SELL
            result.append(
                Position(
                    ticket=p.ticket,
                    symbol=p.symbol,
                    side=side,
                    volume=p.volume,
                    price_open=p.price_open,
                    sl=p.sl if p.sl != 0 else None,
                    tp=p.tp if p.tp != 0 else None,
                    profit=p.profit,
                    swap=p.swap,
                    commission=getattr(p, "commission", 0.0),
                    magic=p.magic,
                    comment=p.comment,
                    time_open=self._clock.from_unix_broker(p.time),
                )
            )
        return result

    def send_order(self, request: OrderRequest) -> OrderResult:
        broker_symbol = self._resolver.broker_symbol(request.symbol)
        action_type = self._action_for_request(request)
        mt5_request: dict[str, Any] = {
            "action": action_type,
            "symbol": broker_symbol,
            "volume": request.volume,
            "deviation": request.deviation_points,
            "magic": request.magic,
            "comment": request.comment,
            "type_filling": _FILLING_MAP[self._cfg.order.filling_mode],
            "type_time": mt5.ORDER_TIME_GTC,
        }
        if request.order_type == OrderType.MARKET:
            mt5_request["type"] = (
                mt5.ORDER_TYPE_BUY if request.side == OrderSide.BUY else mt5.ORDER_TYPE_SELL
            )
            tick = self.last_tick(request.symbol)
            if tick is None:
                raise OrderError("Cannot send market order: tick unavailable")
            mt5_request["price"] = tick.ask if request.side == OrderSide.BUY else tick.bid
        else:
            if request.price is None:
                raise OrderError(f"{request.order_type.value} order requires price")
            mt5_request["type"] = self._pending_type(request.side, request.order_type)
            mt5_request["price"] = request.price

        if request.sl is not None:
            mt5_request["sl"] = request.sl
        if request.tp is not None:
            mt5_request["tp"] = request.tp

        result = mt5.order_send(mt5_request)
        if result is None:
            err = mt5.last_error()
            raise OrderError(f"order_send returned None: {err}")

        success = result.retcode == mt5.TRADE_RETCODE_DONE
        return OrderResult(
            success=success,
            ticket=result.order if success else None,
            price=result.price if success else None,
            volume=result.volume,
            retcode=result.retcode,
            comment=result.comment,
            raw=result._asdict(),
        )

    def modify_position(
        self, ticket: int, sl: float | None = None, tp: float | None = None
    ) -> OrderResult:
        position = self._get_position(ticket)
        request: dict[str, Any] = {
            "action": mt5.TRADE_ACTION_SLTP,
            "position": ticket,
            "symbol": position.symbol,
            "sl": sl if sl is not None else (position.sl or 0.0),
            "tp": tp if tp is not None else (position.tp or 0.0),
        }
        result = mt5.order_send(request)
        if result is None:
            raise OrderError(f"modify_position returned None: {mt5.last_error()}")
        success = result.retcode == mt5.TRADE_RETCODE_DONE
        return OrderResult(
            success=success,
            ticket=ticket,
            price=None,
            volume=position.volume,
            retcode=result.retcode,
            comment=result.comment,
            raw=result._asdict(),
        )

    def close_position(self, ticket: int, volume: float | None = None) -> OrderResult:
        position = self._get_position(ticket)
        close_volume = volume if volume is not None else position.volume
        broker_symbol = position.symbol
        tick = mt5.symbol_info_tick(broker_symbol)
        if tick is None:
            raise OrderError(f"Cannot close: no tick for {broker_symbol}")
        close_side_type = (
            mt5.ORDER_TYPE_SELL if position.side == OrderSide.BUY else mt5.ORDER_TYPE_BUY
        )
        price = tick.bid if position.side == OrderSide.BUY else tick.ask
        request: dict[str, Any] = {
            "action": mt5.TRADE_ACTION_DEAL,
            "position": ticket,
            "symbol": broker_symbol,
            "volume": close_volume,
            "type": close_side_type,
            "price": price,
            "deviation": self._cfg.order.deviation_points,
            "magic": position.magic,
            "comment": f"{self._cfg.order.comment_prefix}-close",
            "type_filling": _FILLING_MAP[self._cfg.order.filling_mode],
            "type_time": mt5.ORDER_TIME_GTC,
        }
        result = mt5.order_send(request)
        if result is None:
            raise OrderError(f"close_position returned None: {mt5.last_error()}")
        success = result.retcode == mt5.TRADE_RETCODE_DONE
        return OrderResult(
            success=success,
            ticket=result.order if success else None,
            price=result.price if success else None,
            volume=close_volume,
            retcode=result.retcode,
            comment=result.comment,
            raw=result._asdict(),
        )

    def _get_position(self, ticket: int) -> Position:
        for p in self.positions():
            if p.ticket == ticket:
                return p
        raise OrderError(f"Position not found: ticket={ticket}")

    @staticmethod
    def _action_for_request(req: OrderRequest) -> int:
        if req.order_type == OrderType.MARKET:
            return mt5.TRADE_ACTION_DEAL
        return mt5.TRADE_ACTION_PENDING

    @staticmethod
    def _pending_type(side: OrderSide, order_type: OrderType) -> int:
        if side == OrderSide.BUY and order_type == OrderType.LIMIT:
            return mt5.ORDER_TYPE_BUY_LIMIT
        if side == OrderSide.SELL and order_type == OrderType.LIMIT:
            return mt5.ORDER_TYPE_SELL_LIMIT
        if side == OrderSide.BUY and order_type == OrderType.STOP:
            return mt5.ORDER_TYPE_BUY_STOP
        if side == OrderSide.SELL and order_type == OrderType.STOP:
            return mt5.ORDER_TYPE_SELL_STOP
        raise OrderError(f"Unsupported pending order: {side.value} {order_type.value}")
