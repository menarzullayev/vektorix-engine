"""A fake MetaTrader5 module — lets us test Mt5Adapter's mapping with NO terminal.

It mimics the MetaTrader5 surface the adapter uses: the constants, the namedtuple-ish
return shapes (account_info, terminal_info, positions_get, symbol_info, order_send,
history_deals_get), and — critically — the failure return shapes the adapter must map
correctly: ``positions_get() is None`` (UNREACHABLE), ``order_send() is None``
(NO_DISPATCH), and retcodes TIMEOUT/CONNECTION/DONE_PARTIAL.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

# ── constants the adapter references on the module ──────────────────────────
TRADE_ACTION_DEAL = 1
TRADE_ACTION_PENDING = 5
TRADE_ACTION_SLTP = 6
TRADE_ACTION_REMOVE = 7
ORDER_TYPE_BUY = 0
ORDER_TYPE_SELL = 1
ORDER_TYPE_BUY_LIMIT = 2
ORDER_TYPE_SELL_LIMIT = 3
ORDER_TYPE_BUY_STOP = 4
ORDER_TYPE_SELL_STOP = 5
ORDER_FILLING_FOK = 0
ORDER_FILLING_IOC = 1
ORDER_FILLING_RETURN = 2
ORDER_TIME_GTC = 0
POSITION_TYPE_BUY = 0
POSITION_TYPE_SELL = 1
DEAL_TYPE_BUY = 0
DEAL_TYPE_SELL = 1
DEAL_ENTRY_IN = 0
DEAL_ENTRY_OUT = 1


class FakeMt5:
    """A programmable fake — set the return values your test needs."""

    def __init__(self) -> None:
        # surface the constants as attributes too (the adapter reads self._mt5.X)
        for name, value in globals().items():
            if name.isupper():
                setattr(self, name, value)
        self.connected = True
        self._account: Any = SimpleNamespace(
            login=123,
            balance=3000.0,
            equity=3000.0,
            margin=0.0,
            margin_free=3000.0,
            margin_level=0.0,
            currency="USD",
            leverage=100,
            server="Demo",
        )
        self._positions: Any = ()
        self._deals: Any = ()
        self._next_order_result: Any = SimpleNamespace(
            retcode=10009,
            order=555,
            deal=777,
            price=1900.0,
            volume=0.1,
            comment="ok",
        )
        # A PASSING order_check returns retcode 0 LIVE (NOT 10009 — that's order_send's
        # DONE). The earlier fake returned 10009 here, which hid the production bug where
        # the adapter only accepted DONE and rejected every live (retcode=0) check.
        self._next_check_result: Any = SimpleNamespace(retcode=0, comment="Done", margin=41.58)
        self._tick = SimpleNamespace(
            time=1_700_000_000, bid=1899.95, ask=1900.05, last=1900.0, volume=1
        )
        self._symbol: Any = SimpleNamespace(
            filling_mode=2,
            digits=2,
            point=0.01,
            volume_min=0.01,
            volume_max=100.0,
            volume_step=0.01,
        )

    # connection
    def initialize(self, **_: Any) -> bool:
        return True

    def shutdown(self) -> None:
        return None

    def terminal_info(self) -> Any:
        return SimpleNamespace(connected=self.connected)

    def last_error(self) -> Any:
        return (1, "fake error")

    # reads
    def account_info(self) -> Any:
        return self._account

    def positions_get(self, **_: Any) -> Any:
        return self._positions

    def orders_get(self, **_: Any) -> Any:
        return ()

    def history_deals_get(self, *_: Any, **__: Any) -> Any:
        return self._deals

    def symbol_info(self, _symbol: str) -> Any:
        return self._symbol

    def symbol_info_tick(self, _symbol: str) -> Any:
        return self._tick

    # writes
    def order_check(self, request: dict[str, Any]) -> Any:
        self.last_check_request: dict[str, Any] = request
        return self._next_check_result

    def order_send(self, request: dict[str, Any]) -> Any:
        self.last_order_request: dict[str, Any] = request
        return self._next_order_result
