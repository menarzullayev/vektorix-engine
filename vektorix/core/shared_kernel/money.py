"""Money and Currency value objects.

Money uses :class:`decimal.Decimal` exclusively — binary ``float`` is rejected at
construction, because float rounding silently corrupts capital figures (balance,
equity, exposure, P&L). Amounts may be negative (P&L, drawdown, equity can go
negative); currencies are validated ISO-4217-style codes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from ._numeric import require_finite_decimal, to_decimal
from .errors import ContractError, CurrencyMismatchError

_ISO_4217 = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True, slots=True)
class Currency:
    """An ISO-4217-style 3-letter currency code (e.g. ``USD``, ``EUR``).

    A validated value object rather than an enum: the set of broker account
    currencies is open, so we validate *format* instead of hardcoding a list.
    """

    code: str

    def __post_init__(self) -> None:
        normalized = self.code.strip().upper()
        if not _ISO_4217.match(normalized):
            raise ContractError(f"Currency must be a 3-letter ISO-4217 code, got {self.code!r}")
        object.__setattr__(self, "code", normalized)

    def __str__(self) -> str:
        return self.code


@dataclass(frozen=True, slots=True)
class Money:
    """An exact monetary amount in a single currency.

    Arithmetic is only defined between identical currencies; mixing currencies
    raises :class:`CurrencyMismatchError` (there is no implicit FX conversion).
    """

    amount: Decimal
    currency: Currency

    def __post_init__(self) -> None:
        require_finite_decimal(self.amount, "Money.amount")

    # ── construction helpers ────────────────────────────────────────────────
    @classmethod
    def of(cls, amount: Decimal | int | str | float, currency: Currency) -> Money:
        """Ergonomic constructor that coerces int/str → Decimal and rejects float.

        Use this for values from untyped sources; the direct constructor requires
        a ``Decimal`` (enforced by the type checker across the codebase).
        """
        return cls(to_decimal(amount), currency)

    @classmethod
    def zero(cls, currency: Currency) -> Money:
        return cls(Decimal(0), currency)

    # ── arithmetic (same-currency only) ─────────────────────────────────────
    def _assert_same_currency(self, other: Money) -> None:
        if self.currency != other.currency:
            raise CurrencyMismatchError(f"cannot combine {self.currency} with {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._assert_same_currency(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._assert_same_currency(other)
        return Money(self.amount - other.amount, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.currency)

    # ── comparisons (same-currency only) ────────────────────────────────────
    def __lt__(self, other: Money) -> bool:
        self._assert_same_currency(other)
        return self.amount < other.amount

    def __le__(self, other: Money) -> bool:
        self._assert_same_currency(other)
        return self.amount <= other.amount

    def __gt__(self, other: Money) -> bool:
        self._assert_same_currency(other)
        return self.amount > other.amount

    def __ge__(self, other: Money) -> bool:
        self._assert_same_currency(other)
        return self.amount >= other.amount

    @property
    def is_zero(self) -> bool:
        return self.amount == 0

    @property
    def is_negative(self) -> bool:
        return self.amount < 0

    def __str__(self) -> str:
        return f"{self.amount} {self.currency}"
