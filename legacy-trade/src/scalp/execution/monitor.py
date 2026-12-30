from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from scalp.brokers.base import Broker, OrderSide
from scalp.execution.magic import ICT_SCALPER_MAGIC_BASE
from scalp.monitoring.logger import get_logger

_log = get_logger("execution")


@dataclass(slots=True)
class ClosedDeal:
    ticket: int
    signal_id: str
    tier_index: int
    side: OrderSide
    symbol: str
    volume: float
    price_open: float
    price_close: float
    time_open: datetime
    time_close: datetime
    profit: float
    swap: float
    commission: float
    magic: int


class PositionMonitor:
    def __init__(self, broker: Broker) -> None:
        self._broker = broker
        self._last_known_tickets: set[int] = set()

    def initial_snapshot(self) -> None:
        positions = self._broker.positions()
        self._last_known_tickets = {p.ticket for p in positions if self._is_ours(p.magic)}

    def detect_closures(self) -> list[int]:
        positions = self._broker.positions()
        current = {p.ticket for p in positions if self._is_ours(p.magic)}
        closed = list(self._last_known_tickets - current)
        opened = list(current - self._last_known_tickets)
        for t in opened:
            self._last_known_tickets.add(t)
        for t in closed:
            self._last_known_tickets.discard(t)
        return closed

    def _is_ours(self, magic: int) -> bool:
        return ICT_SCALPER_MAGIC_BASE + 15 * 10 <= magic <= ICT_SCALPER_MAGIC_BASE + 15 * 10 + 10
