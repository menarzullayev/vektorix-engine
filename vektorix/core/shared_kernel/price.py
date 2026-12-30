"""Price value object.

A Price is a strictly positive market/order price for an instrument, exact
(Decimal, never float). Precision (tick size / digits) is broker-truth carried on
``SymbolSpec``; the Price VO itself only guarantees positivity and exactness.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ._numeric import require_finite_decimal, to_decimal
from .errors import ContractError


@dataclass(frozen=True, slots=True)
class Price:
    """A strictly positive instrument price."""

    value: Decimal

    def __post_init__(self) -> None:
        require_finite_decimal(self.value, "Price.value")
        if self.value <= 0:
            raise ContractError(f"Price must be > 0, got {self.value}")

    @classmethod
    def of(cls, value: Decimal | int | str | float) -> Price:
        """Ergonomic constructor: coerces int/str → Decimal, rejects float."""
        return cls(to_decimal(value))

    def __lt__(self, other: Price) -> bool:
        return self.value < other.value

    def __le__(self, other: Price) -> bool:
        return self.value <= other.value

    def __gt__(self, other: Price) -> bool:
        return self.value > other.value

    def __ge__(self, other: Price) -> bool:
        return self.value >= other.value

    def __str__(self) -> str:
        return str(self.value)
