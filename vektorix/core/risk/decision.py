"""Risk decision taxonomy (E3 RD-1..6).

A RiskDecision is the output of the stateless RiskPolicy. Four outcomes:
APPROVED (with a size), CONDITIONAL (approved at a reduced size), REJECTED (this
order is refused), HALTED (a circuit/connection blocks ALL new entries). Note
RD-6: this decision-layer HALTED is NOT the E2 lifecycle HALTED state — it is a
per-evaluation verdict.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from vektorix.core.shared_kernel import Money, Quantity


class RiskOutcome(enum.Enum):
    APPROVED = "APPROVED"
    CONDITIONAL = "CONDITIONAL"
    REJECTED = "REJECTED"
    HALTED = "HALTED"


@dataclass(frozen=True, slots=True)
class RiskInputs:
    """The per-order inputs a risk evaluation needs beyond the account snapshot."""

    requested_size: Quantity
    intended_exposure: Money
    realized_loss_today: Money


@dataclass(frozen=True, slots=True)
class RiskDecision:
    """The verdict of a risk evaluation."""

    outcome: RiskOutcome
    sizing: Quantity | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        approved = self.outcome in (RiskOutcome.APPROVED, RiskOutcome.CONDITIONAL)
        if approved and self.sizing is None:
            raise ValueError(f"{self.outcome.value} decision must carry a sizing")
        if not approved and self.sizing is not None:
            raise ValueError(f"{self.outcome.value} decision must not carry a sizing")
        if self.outcome in (RiskOutcome.REJECTED, RiskOutcome.HALTED) and self.reason is None:
            raise ValueError(f"{self.outcome.value} decision must carry a reason")

    @property
    def is_approved(self) -> bool:
        return self.outcome in (RiskOutcome.APPROVED, RiskOutcome.CONDITIONAL)

    @classmethod
    def approved(cls, sizing: Quantity) -> RiskDecision:
        return cls(RiskOutcome.APPROVED, sizing=sizing)

    @classmethod
    def conditional(cls, sizing: Quantity, reason: str) -> RiskDecision:
        return cls(RiskOutcome.CONDITIONAL, sizing=sizing, reason=reason)

    @classmethod
    def rejected(cls, reason: str) -> RiskDecision:
        return cls(RiskOutcome.REJECTED, reason=reason)

    @classmethod
    def halted(cls, reason: str) -> RiskDecision:
        return cls(RiskOutcome.HALTED, reason=reason)
