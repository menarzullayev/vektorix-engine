"""RunResult — the immutable, sealed verdict of a backtest or paper run (DL-018).

A RunResult records the metrics of a completed run AND a sealed PASS/FAIL verdict.
The verdict is computed once, at run-end, by the PromotionPolicy (the lifecycle
never re-derives it — I-016). The lifecycle gates only consult ``passed``; the
*thresholds* that produced it live in the PromotionPolicy, OUTSIDE the lifecycle
(the PG-1..6 lifecycle↔policy boundary).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from vektorix.core.shared_kernel import Money, Timestamp

from .states import RunMode


@dataclass(frozen=True, slots=True)
class RunMetrics:
    """The performance metrics of a completed run."""

    win_rate: Decimal
    max_drawdown: Decimal
    pnl: Money
    trade_count: int

    def __post_init__(self) -> None:
        if not (0 <= self.win_rate <= 1):
            raise ValueError(f"win_rate must be in [0, 1], got {self.win_rate}")
        if self.max_drawdown < 0:
            raise ValueError(f"max_drawdown must be >= 0, got {self.max_drawdown}")
        if self.trade_count < 0:
            raise ValueError(f"trade_count must be >= 0, got {self.trade_count}")


@dataclass(frozen=True, slots=True)
class RunResult:
    """An immutable, sealed run outcome (mode + metrics + PASS/FAIL verdict)."""

    mode: RunMode
    metrics: RunMetrics
    passed: bool
    sealed_at: Timestamp

    def to_state(self) -> Mapping[str, object]:
        return {
            "mode": self.mode.value,
            "win_rate": self.metrics.win_rate,
            "max_drawdown": self.metrics.max_drawdown,
            "pnl_amount": self.metrics.pnl.amount,
            "pnl_currency": self.metrics.pnl.currency.code,
            "trade_count": self.metrics.trade_count,
            "passed": self.passed,
            "sealed_at": self.sealed_at.value,
        }

    @classmethod
    def from_state(cls, state: Mapping[str, object]) -> RunResult:
        from datetime import datetime

        from vektorix.core.shared_kernel import Currency

        win_rate = state["win_rate"]
        max_dd = state["max_drawdown"]
        pnl_amount = state["pnl_amount"]
        sealed = state["sealed_at"]
        assert isinstance(win_rate, Decimal)
        assert isinstance(max_dd, Decimal)
        assert isinstance(pnl_amount, Decimal)
        assert isinstance(sealed, datetime)
        return cls(
            mode=RunMode(str(state["mode"])),
            metrics=RunMetrics(
                win_rate=win_rate,
                max_drawdown=max_dd,
                pnl=Money(pnl_amount, Currency(str(state["pnl_currency"]))),
                trade_count=int(state["trade_count"]),  # type: ignore[call-overload]
            ),
            passed=bool(state["passed"]),
            sealed_at=Timestamp(sealed),
        )
