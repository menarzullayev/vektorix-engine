"""EXECUTION module: the order/exit execution layer (the seam over the broker).

P5b adds the reversal-safe exit lifecycle (E1 Story 3b) and the flatten model
(FlattenInitiated ≠ FlattenConfirmed, AL-7). The OrderIntent entry entity and the
execution application service arrive in P7.
"""

from __future__ import annotations

from .control import (
    AdminGate,
    CommandType,
    ControlCommand,
    HumanOverrideService,
    OverrideOutcome,
)
from .errors import ExecutionError, ExitResubmitBlocked, ReversalGuardError
from .exit import ExitOrder, ExitOrderState, exit_key_for
from .flatten import FlattenRequest, FlattenState
from .reconciliation import ReconcileOutcome, ReconciliationService
from .service import ExecutionService

__all__ = [
    "AdminGate",
    "CommandType",
    "ControlCommand",
    "ExecutionError",
    "ExecutionService",
    "ExitOrder",
    "ExitOrderState",
    "ExitResubmitBlocked",
    "FlattenRequest",
    "FlattenState",
    "HumanOverrideService",
    "OverrideOutcome",
    "ReconcileOutcome",
    "ReconciliationService",
    "ReversalGuardError",
    "exit_key_for",
]
