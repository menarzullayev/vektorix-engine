"""Shared-kernel error types.

Contract-layer errors are raised when a value object is constructed with data
that violates its invariant. They are *programming/usage* errors (a caller built
an illegal value), never a way to model broker/domain uncertainty — uncertainty
is modelled explicitly with result types (e.g. ``SubmitResult.UNKNOWN``,
``BrokerReadResult.unreachable``), never with exceptions.
"""

from __future__ import annotations


class ContractError(ValueError):
    """Base class for value-object invariant violations in the shared kernel."""


class CurrencyMismatchError(ContractError):
    """Raised when two :class:`Money` values of different currencies are combined."""
