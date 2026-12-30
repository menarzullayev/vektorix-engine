from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from scalp.config.models import AdaptiveRiskConfig
from scalp.monitoring.logger import get_logger

_log = get_logger("risk")


@dataclass(slots=True)
class RiskState:
    rolling_outcomes: deque[bool] = field(default_factory=lambda: deque(maxlen=20))
    total_trades: int = 0
    total_wins: int = 0
    consecutive_losses: int = 0

    def to_dict(self) -> dict:
        return {
            "rolling_outcomes": list(self.rolling_outcomes),
            "total_trades": self.total_trades,
            "total_wins": self.total_wins,
            "consecutive_losses": self.consecutive_losses,
        }

    @classmethod
    def from_dict(cls, data: dict, window: int) -> "RiskState":
        state = cls(rolling_outcomes=deque(maxlen=window))
        for outcome in data.get("rolling_outcomes", []):
            state.rolling_outcomes.append(bool(outcome))
        state.total_trades = int(data.get("total_trades", 0))
        state.total_wins = int(data.get("total_wins", 0))
        state.consecutive_losses = int(data.get("consecutive_losses", 0))
        return state


class AdaptiveRisk:
    def __init__(self, cfg: AdaptiveRiskConfig, state_path: Path) -> None:
        self._cfg = cfg
        self._state_path = state_path
        self._state = self._load()

    def _load(self) -> RiskState:
        if self._state_path.exists():
            try:
                data = json.loads(self._state_path.read_text())
                return RiskState.from_dict(data, self._cfg.rolling_window_trades)
            except Exception as exc:
                _log.warning("Failed to load risk state: {}; starting fresh", exc)
        return RiskState(rolling_outcomes=deque(maxlen=self._cfg.rolling_window_trades))

    def save(self) -> None:
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        self._state_path.write_text(json.dumps(self._state.to_dict(), indent=2))

    def record_outcome(self, won: bool) -> None:
        self._state.rolling_outcomes.append(won)
        self._state.total_trades += 1
        if won:
            self._state.total_wins += 1
            self._state.consecutive_losses = 0
        else:
            self._state.consecutive_losses += 1
        self.save()

    def current_wr(self) -> float:
        alpha = self._cfg.bayesian_smoothing_prior_alpha
        beta = self._cfg.bayesian_smoothing_prior_beta
        wins = sum(1 for o in self._state.rolling_outcomes if o)
        losses = len(self._state.rolling_outcomes) - wins
        return (alpha + wins) / (alpha + beta + wins + losses)

    def current_risk_pct(self, ml_confidence: float | None = None) -> float:
        wr = self.current_wr()
        base = self._cfg.tiers[-1].risk_pct
        for tier in self._cfg.tiers:
            if tier.wr_min <= wr < tier.wr_max:
                base = tier.risk_pct
                break
        if (
            ml_confidence is not None
            and self._cfg.ml_confidence_scaling.enabled
        ):
            scale = max(0.1, (ml_confidence - 0.5) * 2.0)
            base = base * scale
        return min(base, self._cfg.max_risk_cap)

    def consecutive_losses(self) -> int:
        return self._state.consecutive_losses

    def stats(self) -> dict[str, float | int]:
        return {
            "rolling_wr": self.current_wr(),
            "rolling_window": len(self._state.rolling_outcomes),
            "total_trades": self._state.total_trades,
            "total_wins": self._state.total_wins,
            "consecutive_losses": self._state.consecutive_losses,
        }
