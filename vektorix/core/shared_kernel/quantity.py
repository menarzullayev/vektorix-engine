"""Quantity (order/position size) value object.

A Quantity is a strictly positive volume (lots/units). Zero or negative is not a
quantity — *flatness* is modelled by the ABSENCE of a position, never by a
zero-size one (this keeps "flat" and "tiny position" from ever being confused).
Broker lot-step / min-lot rounding is an adapter concern, applied before submit.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ._numeric import require_finite_decimal, to_decimal
from .errors import ContractError


@dataclass(frozen=True, slots=True)
class Quantity:
    """A strictly positive trade size, exact (Decimal, never float)."""

    value: Decimal

    def __post_init__(self) -> None:
        require_finite_decimal(self.value, "Quantity.value")
        if self.value <= 0:
            raise ContractError(f"Quantity must be > 0, got {self.value}")

    @classmethod
    def of(cls, value: Decimal | int | str | float) -> Quantity:
        """Ergonomic constructor: coerces int/str → Decimal, rejects float."""
        return cls(to_decimal(value))

    def __str__(self) -> str:
        return str(self.value)
