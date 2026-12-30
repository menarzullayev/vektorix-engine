"""MarketDataPort and its published-language read models.

The Market Data supporting context delivers normalized :class:`Bar`s and
:class:`Tick`s to the Core through this port (Published Language). The Core never
sees the feed's internals. A ``None`` return means "no data / unreachable" and is
the caller's to handle explicitly — there is no silent empty-vs-error collapse.
"""

from __future__ import annotations

import enum
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol, runtime_checkable

from vektorix.core.shared_kernel import ContractError, Instrument, Price, Timestamp


class Timeframe(enum.Enum):
    """Bar aggregation interval."""

    M1 = "M1"
    M5 = "M5"
    M15 = "M15"
    M30 = "M30"
    H1 = "H1"
    H4 = "H4"
    D1 = "D1"
    W1 = "W1"


@dataclass(frozen=True, slots=True)
class TimeRange:
    """A closed [start, end] interval in canonical UTC."""

    start: Timestamp
    end: Timestamp

    def __post_init__(self) -> None:
        if self.start > self.end:
            raise ContractError(f"TimeRange.start ({self.start}) must be <= end ({self.end})")


@dataclass(frozen=True, slots=True)
class Bar:
    """A normalized OHLCV bar (Published Language of Market Data).

    Bar volume is a non-negative Decimal, NOT a :class:`Quantity` — a bar may have
    zero traded/tick volume, whereas a Quantity is strictly positive.
    """

    instrument: Instrument
    timeframe: Timeframe
    timestamp: Timestamp
    open: Price
    high: Price
    low: Price
    close: Price
    volume: Decimal | None = None

    def __post_init__(self) -> None:
        if self.high < self.low:
            raise ContractError(f"Bar.high ({self.high}) must be >= low ({self.low})")
        if not (self.low <= self.open <= self.high):
            raise ContractError("Bar.open must lie within [low, high]")
        if not (self.low <= self.close <= self.high):
            raise ContractError("Bar.close must lie within [low, high]")
        if self.volume is not None and self.volume < 0:
            raise ContractError(f"Bar.volume must be >= 0, got {self.volume}")


@dataclass(frozen=True, slots=True)
class Tick:
    """A normalized quote (bid/ask/last) at an instant.

    Also returned by ``BrokerPort.get_tick`` to price a market order. At least one
    of bid/ask/last must be present (an empty quote is meaningless).
    """

    instrument: Instrument
    timestamp: Timestamp
    bid: Price | None = None
    ask: Price | None = None
    last: Price | None = None

    def __post_init__(self) -> None:
        if self.bid is None and self.ask is None and self.last is None:
            raise ContractError("Tick must carry at least one of bid/ask/last")
        if self.bid is not None and self.ask is not None and self.ask < self.bid:
            raise ContractError(f"Tick.ask ({self.ask}) must be >= bid ({self.bid})")


@runtime_checkable
class MarketDataPort(Protocol):
    """Normalized market-data access (bars/ticks/history) defined by the Core."""

    def get_latest_bar(self, instrument: Instrument, timeframe: Timeframe) -> Bar | None:
        """Latest closed bar, or None when no data / unreachable."""
        ...

    def get_latest_tick(self, instrument: Instrument) -> Tick | None:
        """Latest quote, or None when no data / unreachable."""
        ...

    def get_history(
        self, instrument: Instrument, timeframe: Timeframe, time_range: TimeRange
    ) -> Sequence[Bar]:
        """Historical bars over a range (possibly empty)."""
        ...
