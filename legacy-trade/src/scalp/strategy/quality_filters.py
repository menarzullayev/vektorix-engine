from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from scalp.strategy.poi_tracker import TrackedPOI


@dataclass(frozen=True, slots=True)
class FreshnessScore:
    age_hours: float
    bonus: int
    label: str


def poi_freshness(poi: TrackedPOI, now_utc: datetime) -> FreshnessScore:
    age = now_utc - poi.origin_time
    age_hours = age.total_seconds() / 3600.0

    if age_hours <= 0.5:
        return FreshnessScore(age_hours, +2, "fresh_<30min")
    if age_hours <= 2.0:
        return FreshnessScore(age_hours, +1, "recent_30min-2h")
    if age_hours <= 8.0:
        return FreshnessScore(age_hours, 0, "normal_2h-8h")
    if age_hours <= 24.0:
        return FreshnessScore(age_hours, -1, "stale_8h-24h")
    return FreshnessScore(age_hours, -2, "ancient_>24h")
