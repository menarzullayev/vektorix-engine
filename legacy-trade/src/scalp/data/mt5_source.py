from __future__ import annotations

from datetime import datetime

from scalp.brokers.base import Broker
from scalp.core.events import Bar, Timeframe


class MT5DataSource:
    def __init__(self, broker: Broker, symbol: str) -> None:
        self._broker = broker
        self._symbol = symbol

    def fetch_recent(self, tf: Timeframe, count: int) -> list[Bar]:
        return self._broker.copy_rates(self._symbol, tf, count)

    def fetch_from(self, tf: Timeframe, start: datetime, count: int) -> list[Bar]:
        return self._broker.copy_rates_from(self._symbol, tf, start, count)
