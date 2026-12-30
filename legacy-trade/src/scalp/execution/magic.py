from __future__ import annotations

STRATEGY_ID = 1
ICT_SCALPER_MAGIC_BASE = STRATEGY_ID * 1000


def magic_for_tier(tier_index: int) -> int:
    return ICT_SCALPER_MAGIC_BASE + 15 * 10 + tier_index


def base_magic() -> int:
    return ICT_SCALPER_MAGIC_BASE + 15
