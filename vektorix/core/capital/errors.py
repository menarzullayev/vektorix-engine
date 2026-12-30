"""Capital-module domain errors."""

from __future__ import annotations


class CapitalError(Exception):
    """Base class for Account/Capital domain rule violations."""


class InvalidConnectionTransition(CapitalError):
    """Raised on a forbidden ConnectionState transition (e.g. RECONNECTING→CONNECTED)."""


class ConnectionNotReady(CapitalError):
    """Raised when a trading snapshot is requested while not CONNECTED (I-017)."""


class ExposureCapExceeded(CapitalError):
    """Raised when a reservation would push total exposure past the cap (I-008)."""


class UnknownExposureReservation(CapitalError):
    """Raised when committing/releasing an exposure key that was never reserved."""
