"""PromotionPolicy — the lifecycle↔policy boundary (PG-1..6).

A stateless domain service that decides whether a run's metrics clear the bar to
be promotable, and seals that decision into a :class:`RunResult`. Thresholds live
here, NOT in the lifecycle state machine — the lifecycle only asks "is there a
passing RunResult of the required mode?" (I-016). This separation keeps the
state machine free of tunable numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from vektorix.core.shared_kernel import Timestamp

from .run_result import RunMetrics, RunResult
from .states import RunMode


@dataclass(frozen=True, slots=True)
class PromotionThresholds:
    """Tunable promotion bar (policy numbers, outside the lifecycle)."""

    min_win_rate: Decimal
    max_drawdown: Decimal
    min_trades: int


class PromotionPolicy:
    """Stateless: evaluates metrics against thresholds and seals a RunResult."""

    def __init__(self, thresholds: PromotionThresholds) -> None:
        self._t = thresholds

    def evaluate(self, metrics: RunMetrics) -> bool:
        return (
            metrics.win_rate >= self._t.min_win_rate
            and metrics.max_drawdown <= self._t.max_drawdown
            and metrics.trade_count >= self._t.min_trades
        )

    def seal(self, mode: RunMode, metrics: RunMetrics, sealed_at: Timestamp) -> RunResult:
        """Produce the immutable RunResult with its verdict fixed at run-end."""
        return RunResult(
            mode=mode, metrics=metrics, passed=self.evaluate(metrics), sealed_at=sealed_at
        )
