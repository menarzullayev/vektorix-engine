from __future__ import annotations

from datetime import datetime

from scalp.config.models import SessionFilterConfig, TimeExitConfig
from scalp.core.clock import Clock


def check_session(
    now_utc: datetime,
    cfg: SessionFilterConfig,
    clock: Clock,
    in_killzone: bool,
    time_exit_cfg: TimeExitConfig | None = None,
) -> tuple[bool, str]:
    if cfg.require_killzone and not in_killzone:
        return False, "Outside killzone"
    if clock.is_in_window(
        now_utc, cfg.rollover_skip_start_utc, cfg.rollover_skip_end_utc, "UTC"
    ):
        return False, "Inside rollover window"
    if time_exit_cfg is not None and time_exit_cfg.enforce_friday_cutoff:
        if now_utc.weekday() == 4:
            no_new_after = clock.parse_hhmm(time_exit_cfg.friday_no_new_after_utc)
            if now_utc.time() >= no_new_after:
                return False, "Friday late session: no new entries"
    return True, ""
