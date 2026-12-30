from __future__ import annotations

from scalp.config.models import MarginFilterConfig


def check_margin(margin_level_pct: float, cfg: MarginFilterConfig) -> tuple[bool, str]:
    if margin_level_pct <= 0:
        return True, ""
    if margin_level_pct < cfg.min_level_pct:
        return False, f"Margin level {margin_level_pct:.0f}% < min {cfg.min_level_pct:.0f}%"
    return True, ""
