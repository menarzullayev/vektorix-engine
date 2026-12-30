"""RISK module: the stateless RiskPolicy domain service (the strategy↔capital seam).

RiskPolicy is a pure function over an AccountSnapshot + RiskParameters; the durable
risk state (exposure, peak_equity, circuits) lives on the Account (ADR-006). This
module holds the decision taxonomy, the parameters, and the daily-loss boundary.
"""

from __future__ import annotations

from .daily_loss import trading_day_start
from .decision import RiskDecision, RiskInputs, RiskOutcome
from .parameters import RiskParameters
from .policy import RiskPolicy

__all__ = [
    "RiskDecision",
    "RiskInputs",
    "RiskOutcome",
    "RiskParameters",
    "RiskPolicy",
    "trading_day_start",
]
