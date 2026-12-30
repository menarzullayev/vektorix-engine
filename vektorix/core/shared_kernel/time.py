"""Time value objects: Timestamp and Duration.

Every instant in the Core is a timezone-aware UTC :class:`Timestamp`. Naive
datetimes are rejected at construction — naive/local time is the root of the
legacy "deals appear late" class (VEK-1 F-C). Timestamps must be obtained through
``ClockPort.now()``, never ``datetime.now()`` directly in domain code (I-007,
ADR-003) — the VO cannot enforce *where* it came from, but it guarantees the
representation is unambiguous (tz-aware UTC).

Broker server time ↔ UTC conversion (the windowed reconciliation lookup, F-C) is
introduced with reconciliation (P8); at P1 a Timestamp is canonical UTC.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .errors import ContractError


@dataclass(frozen=True, slots=True)
class Timestamp:
    """A timezone-aware instant, normalized to UTC."""

    value: datetime

    def __post_init__(self) -> None:
        value = self.value
        if not isinstance(value, datetime):
            raise ContractError(f"Timestamp.value must be datetime, got {type(value).__name__}")
        if value.tzinfo is None or value.utcoffset() is None:
            raise ContractError(
                "Timestamp must be timezone-aware (naive datetimes are forbidden — "
                "they are the root of the 'deals appear late' timezone bug)"
            )
        object.__setattr__(self, "value", value.astimezone(UTC))

    @classmethod
    def from_epoch_seconds(cls, seconds: float) -> Timestamp:
        return cls(datetime.fromtimestamp(seconds, tz=UTC))

    @property
    def epoch_seconds(self) -> float:
        return self.value.timestamp()

    def __lt__(self, other: Timestamp) -> bool:
        return self.value < other.value

    def __le__(self, other: Timestamp) -> bool:
        return self.value <= other.value

    def __gt__(self, other: Timestamp) -> bool:
        return self.value > other.value

    def __ge__(self, other: Timestamp) -> bool:
        return self.value >= other.value

    def __str__(self) -> str:
        return self.value.isoformat()


@dataclass(frozen=True, slots=True)
class Duration:
    """A non-negative span of time (e.g. probe latency, heartbeat staleness)."""

    value: timedelta

    def __post_init__(self) -> None:
        if not isinstance(self.value, timedelta):
            raise ContractError(
                f"Duration.value must be timedelta, got {type(self.value).__name__}"
            )
        if self.value < timedelta(0):
            raise ContractError(f"Duration must be >= 0, got {self.value}")

    @classmethod
    def from_milliseconds(cls, ms: float) -> Duration:
        return cls(timedelta(milliseconds=ms))

    @property
    def milliseconds(self) -> float:
        return self.value / timedelta(milliseconds=1)
