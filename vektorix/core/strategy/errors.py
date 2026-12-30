"""Strategy-module domain errors."""

from __future__ import annotations


class StrategyError(Exception):
    """Base class for Strategy lifecycle rule violations."""


class InvalidLifecycleTransition(StrategyError):
    """Raised on a forbidden lifecycle transition (e.g. BACKTEST_COMPLETE→LIVE, L-3)."""


class PromotionDenied(StrategyError):
    """Raised when a promotion gate's preconditions are not met (Gate-1/Gate-2)."""


class NakedPositionError(StrategyError):
    """Raised on an attempt to ARCHIVE while positions may still be open (L-5/L-10)."""
