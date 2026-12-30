from __future__ import annotations

from dataclasses import dataclass, field

from scalp.config.models import ConfluenceConfig
from scalp.strategy.signal import SignalTier


@dataclass(slots=True)
class ConfluenceResult:
    score: int
    max_score: int
    breakdown: dict[str, int] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)
    tier: SignalTier = SignalTier.BRONZE


class ConfluenceScorer:
    def __init__(self, cfg: ConfluenceConfig) -> None:
        self._cfg = cfg

    def score(self, contributions: dict[str, int], reasons: list[str]) -> ConfluenceResult:
        total = sum(contributions.values())
        max_total = sum(self._cfg.layers.values()) if self._cfg.layers else 0
        tier = self._tier(total)
        return ConfluenceResult(
            score=total,
            max_score=max_total,
            breakdown=contributions,
            reasons=reasons,
            tier=tier,
        )

    def _tier(self, score: int) -> SignalTier:
        if score >= self._cfg.diamond_threshold:
            return SignalTier.DIAMOND
        if score >= self._cfg.gold_threshold:
            return SignalTier.GOLD
        if score >= self._cfg.silver_threshold:
            return SignalTier.SILVER
        return SignalTier.BRONZE
