"""RiskParameters — the immutable risk configuration bound to a strategy (I-005).

Read by the stateless RiskPolicy. These are the per-Account / per-strategy limits
(RP-1..8): exposure cap (I-008/I-012), margin floor (I-009), daily-loss limit,
drawdown limit (ADR-006), and max position size. Tunable numbers live here, never
in the decision logic.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from vektorix.core.shared_kernel import ContractError, Money, Quantity


@dataclass(frozen=True, slots=True)
class RiskParameters:
    total_exposure_cap: Money
    margin_floor: Decimal
    daily_loss_limit: Money
    drawdown_limit: Decimal
    max_position_size: Quantity

    def __post_init__(self) -> None:
        if self.margin_floor < 0:
            raise ContractError(f"margin_floor must be >= 0, got {self.margin_floor}")
        if not (0 < self.drawdown_limit <= 1):
            raise ContractError(f"drawdown_limit must be in (0, 1], got {self.drawdown_limit}")
        if self.total_exposure_cap.is_negative:
            raise ContractError("total_exposure_cap must be >= 0")
        if self.daily_loss_limit.is_negative:
            raise ContractError("daily_loss_limit must be >= 0")
