from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from scalp.core.events import Bar, Tick, Timeframe


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


@dataclass(frozen=True, slots=True)
class OrderRequest:
    symbol: str
    side: OrderSide
    order_type: OrderType
    volume: float
    price: float | None = None
    sl: float | None = None
    tp: float | None = None
    deviation_points: int = 20
    magic: int = 0
    comment: str = ""


@dataclass(frozen=True, slots=True)
class OrderResult:
    success: bool
    ticket: int | None
    price: float | None
    volume: float
    retcode: int
    comment: str
    raw: dict | None = None


@dataclass(frozen=True, slots=True)
class Position:
    ticket: int
    symbol: str
    side: OrderSide
    volume: float
    price_open: float
    sl: float | None
    tp: float | None
    profit: float
    swap: float
    commission: float
    magic: int
    comment: str
    time_open: datetime


@dataclass(frozen=True, slots=True)
class AccountInfo:
    login: int
    balance: float
    equity: float
    margin: float
    margin_free: float
    margin_level: float
    currency: str
    leverage: int
    server: str


class Broker(ABC):
    @abstractmethod
    def connect(self) -> None: ...

    @abstractmethod
    def disconnect(self) -> None: ...

    @abstractmethod
    def is_connected(self) -> bool: ...

    @abstractmethod
    def account_info(self) -> AccountInfo: ...

    @abstractmethod
    def symbol_info(self, symbol: str) -> dict: ...

    @abstractmethod
    def select_symbol(self, symbol: str) -> bool: ...

    @abstractmethod
    def last_tick(self, symbol: str) -> Tick | None: ...

    @abstractmethod
    def copy_rates(self, symbol: str, timeframe: Timeframe, count: int) -> list[Bar]: ...

    @abstractmethod
    def copy_rates_from(
        self, symbol: str, timeframe: Timeframe, start: datetime, count: int
    ) -> list[Bar]: ...

    @abstractmethod
    def positions(self, magic: int | None = None) -> list[Position]: ...

    @abstractmethod
    def send_order(self, request: OrderRequest) -> OrderResult: ...

    @abstractmethod
    def modify_position(
        self, ticket: int, sl: float | None = None, tp: float | None = None
    ) -> OrderResult: ...

    @abstractmethod
    def close_position(self, ticket: int, volume: float | None = None) -> OrderResult: ...
