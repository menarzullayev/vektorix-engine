"""Numeric coercion + validation for the money/price/quantity value objects.

Two invariants are enforced here, at a single choke point, for every capital or
price figure:

* **no binary float** — float rounding silently corrupts balances, P&L and prices.
  Broker floats must be converted via ``str`` at the ACL (``Decimal(str(x))``),
  never ``Decimal(x)`` directly.
* **finite only** — ``NaN`` / ``sNaN`` / ``±Infinity`` are valid IEEE-754 Decimals
  and slip past a naive ``value <= 0`` guard (``Decimal('NaN') <= 0`` is False, so
  a NaN would masquerade as a valid positive figure). They are rejected here so a
  non-finite value can never poison a downstream Risk comparison.

``to_decimal`` is the ergonomic coercion used by the ``.of()`` smart constructors;
``require_finite_decimal`` is the runtime guard the *direct* constructors call, so
the no-float / finite law holds at runtime (the ACL boundary), not only at
type-check time. It takes ``object`` so its ``isinstance`` checks stay reachable
even though the dataclass field is typed ``Decimal``.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .errors import ContractError


def to_decimal(value: Decimal | int | str | float) -> Decimal:
    """Coerce an int/str/Decimal to a finite Decimal; reject float, bool, non-finite."""
    if isinstance(value, bool):
        raise ContractError("bool is not a numeric value")
    if isinstance(value, float):
        raise ContractError(
            "float is forbidden for capital/price figures (it corrupts precision); "
            "convert at the adapter boundary with Decimal(str(value))"
        )
    if isinstance(value, Decimal):
        result = value
    else:
        try:
            result = Decimal(value)
        except InvalidOperation as exc:
            raise ContractError(f"cannot parse {value!r} as a decimal") from exc
    if not result.is_finite():
        raise ContractError(f"non-finite value {result} is not a valid capital/price figure")
    return result


def require_finite_decimal(value: object, field: str) -> None:
    """Runtime guard for a direct constructor: value must be a finite Decimal.

    Rejects float/int/str/anything non-Decimal (the direct constructor is
    Decimal-only; use ``.of()`` for coercion) and rejects NaN/±Infinity.
    """
    if not isinstance(value, Decimal):
        raise ContractError(
            f"{field} must be a Decimal (got {type(value).__name__}); the direct "
            "constructor does not coerce — use .of() for int/str, or Decimal(str(x))"
        )
    if not value.is_finite():
        raise ContractError(f"{field} must be finite (no NaN/Infinity), got {value}")
