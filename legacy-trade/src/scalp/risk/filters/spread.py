from __future__ import annotations

from scalp.config.models import SpreadFilterConfig


def check_spread(current_spread_points: int, cfg: SpreadFilterConfig) -> tuple[bool, str]:
    if current_spread_points > cfg.hard_cap_points:
        return False, f"Spread {current_spread_points} > hard cap {cfg.hard_cap_points}"
    if current_spread_points > cfg.typical_max_points:
        return False, f"Spread {current_spread_points} > typical max {cfg.typical_max_points}"
    return True, ""
