"""STRATEGY module: the StrategyInstance Aggregate Root and its lifecycle.

StrategyInstance owns the 12-state lifecycle (E2), RunResult history, and the
promotion gates (Gate-1 paper, Gate-2 live). PromotionPolicy is a separate
stateless domain service holding the thresholds (the lifecycle↔policy boundary).
State-based (ADR-003); attribution is the instance id (ADR-005).
"""

from __future__ import annotations

from .errors import (
    InvalidLifecycleTransition,
    NakedPositionError,
    PromotionDenied,
    StrategyError,
)
from .promotion import PromotionPolicy, PromotionThresholds
from .repository import StrategyRepository
from .run_result import RunMetrics, RunResult
from .states import RunMode, StrategyState
from .strategy_instance import Approval, StrategyInstance

__all__ = [
    "Approval",
    "InvalidLifecycleTransition",
    "NakedPositionError",
    "PromotionDenied",
    "PromotionPolicy",
    "PromotionThresholds",
    "RunMetrics",
    "RunMode",
    "RunResult",
    "StrategyError",
    "StrategyInstance",
    "StrategyRepository",
    "StrategyState",
]
