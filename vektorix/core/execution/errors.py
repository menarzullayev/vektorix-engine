"""Execution-module domain errors."""

from __future__ import annotations


class ExecutionError(Exception):
    """Base class for execution/exit rule violations."""


class ReversalGuardError(ExecutionError):
    """Raised when a close would risk reversing into a new opposite position (EX-2)."""


class ExitResubmitBlocked(ExecutionError):
    """Raised on a resend that is not allowed yet (CLOSE_UNKNOWN must resolve first, EX-1)."""
