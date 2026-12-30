from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from scalp.config.models import KillzoneWindow, SilverBulletWindow
from scalp.core.clock import Clock


@dataclass(frozen=True, slots=True)
class KillzoneStatus:
    in_any: bool
    in_primary: bool
    in_overlap_highest: bool
    in_silver_bullet: bool
    active_zone_name: str | None


def evaluate_killzones(
    now_utc: datetime,
    clock: Clock,
    killzones: dict[str, KillzoneWindow],
    silver_bullet_windows: list[SilverBulletWindow],
) -> KillzoneStatus:
    in_any = False
    in_primary = False
    in_overlap = False
    active_zone: str | None = None

    for name, kz in killzones.items():
        if not kz.tradable:
            continue
        if clock.is_in_killzone(now_utc, kz):
            in_any = True
            active_zone = active_zone or name
            if kz.priority == "primary":
                in_primary = True
            if kz.priority == "highest":
                in_overlap = True

    in_sb = clock.is_in_silver_bullet(now_utc, silver_bullet_windows)

    return KillzoneStatus(
        in_any=in_any,
        in_primary=in_primary,
        in_overlap_highest=in_overlap,
        in_silver_bullet=in_sb,
        active_zone_name=active_zone,
    )
