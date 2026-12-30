from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Timeframe(str, Enum):
    M1 = "M1"
    M5 = "M5"
    M15 = "M15"
    H1 = "H1"
    H4 = "H4"
    D1 = "D1"
    W1 = "W1"

    @property
    def minutes(self) -> int:
        return _TIMEFRAME_MINUTES[self]


_TIMEFRAME_MINUTES: dict[Timeframe, int] = {
    Timeframe.M1: 1,
    Timeframe.M5: 5,
    Timeframe.M15: 15,
    Timeframe.H1: 60,
    Timeframe.H4: 240,
    Timeframe.D1: 1440,
    Timeframe.W1: 10080,
}


ALL_TIMEFRAMES: list[Timeframe] = [
    Timeframe.W1,
    Timeframe.D1,
    Timeframe.H4,
    Timeframe.H1,
    Timeframe.M15,
    Timeframe.M5,
    Timeframe.M1,
]


@dataclass(frozen=True, slots=True)
class Bar:
    time: datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: int
    real_volume: int = 0
    spread: int = 0


@dataclass(frozen=True, slots=True)
class Tick:
    time: datetime
    bid: float
    ask: float
    last: float = 0.0
    volume: int = 0


class EventType(str, Enum):
    BOOT = "boot"
    NEW_TICK = "new_tick"
    NEW_BAR = "new_bar"
    SIGNAL_GENERATED = "signal_generated"
    SIGNAL_REJECTED = "signal_rejected"
    ORDER_PLACED = "order_placed"
    ORDER_FILLED = "order_filled"
    ORDER_REJECTED = "order_rejected"
    POSITION_OPENED = "position_opened"
    POSITION_PARTIAL_CLOSE = "position_partial_close"
    POSITION_CLOSED = "position_closed"
    SL_MOVED = "sl_moved"
    KILL_SWITCH_TOGGLED = "kill_switch_toggled"
    CONNECTION_LOST = "connection_lost"
    CONNECTION_RESTORED = "connection_restored"
    HEARTBEAT = "heartbeat"
    DAILY_SUMMARY = "daily_summary"
    DRIFT_DETECTED = "drift_detected"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class Event:
    type: EventType
    timestamp: datetime
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class NewBarEvent:
    timeframe: Timeframe
    bar: Bar
    symbol: str


@dataclass(frozen=True, slots=True)
class NewTickEvent:
    tick: Tick
    symbol: str
