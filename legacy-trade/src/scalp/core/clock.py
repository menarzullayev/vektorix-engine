from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from typing import Literal

import pytz

from scalp.config.models import KillzoneWindow, SilverBulletWindow


UTC = pytz.UTC


class Clock:
    def __init__(self, broker_timezone: str = "EET", broker_dst_aware: bool = True) -> None:
        self._broker_tz = pytz.timezone(broker_timezone)
        self._broker_dst_aware = broker_dst_aware

    def now_utc(self) -> datetime:
        return datetime.now(timezone.utc)

    def now_broker(self) -> datetime:
        return self.now_utc().astimezone(self._broker_tz)

    def broker_to_utc(self, broker_time: datetime) -> datetime:
        if broker_time.tzinfo is None:
            broker_time = self._broker_tz.localize(broker_time)
        return broker_time.astimezone(UTC)

    def utc_to_broker(self, utc_time: datetime) -> datetime:
        if utc_time.tzinfo is None:
            utc_time = utc_time.replace(tzinfo=timezone.utc)
        return utc_time.astimezone(self._broker_tz)

    def utc_to_zone(self, utc_time: datetime, tz_name: str) -> datetime:
        if utc_time.tzinfo is None:
            utc_time = utc_time.replace(tzinfo=timezone.utc)
        return utc_time.astimezone(pytz.timezone(tz_name))

    def from_unix_broker(self, unix_seconds: float) -> datetime:
        broker_naive = datetime.fromtimestamp(unix_seconds, tz=self._broker_tz)
        return broker_naive.astimezone(UTC)

    def is_in_window(
        self,
        check_utc: datetime,
        start_hhmm: str,
        end_hhmm: str,
        tz_name: str = "UTC",
    ) -> bool:
        local_time = self.utc_to_zone(check_utc, tz_name)
        start = self._parse_hhmm(start_hhmm)
        end = self._parse_hhmm(end_hhmm)
        current = local_time.time()
        if start <= end:
            return start <= current <= end
        return current >= start or current <= end

    def is_in_killzone(self, check_utc: datetime, killzone: KillzoneWindow) -> bool:
        if not killzone.tradable:
            return False
        return self.is_in_window(check_utc, killzone.start, killzone.end, killzone.tz)

    def is_in_silver_bullet(self, check_utc: datetime, windows: list[SilverBulletWindow]) -> bool:
        return any(self.is_in_window(check_utc, w.start, w.end, w.tz) for w in windows)

    def next_bar_close(self, current_utc: datetime, tf_minutes: int) -> datetime:
        if current_utc.tzinfo is None:
            current_utc = current_utc.replace(tzinfo=timezone.utc)
        epoch_min = int(current_utc.timestamp() // 60)
        bars_since_epoch = epoch_min // tf_minutes
        next_close_min = (bars_since_epoch + 1) * tf_minutes
        return datetime.fromtimestamp(next_close_min * 60, tz=timezone.utc)

    def floor_to_bar(self, dt_utc: datetime, tf_minutes: int) -> datetime:
        if dt_utc.tzinfo is None:
            dt_utc = dt_utc.replace(tzinfo=timezone.utc)
        epoch_min = int(dt_utc.timestamp() // 60)
        floored_min = (epoch_min // tf_minutes) * tf_minutes
        return datetime.fromtimestamp(floored_min * 60, tz=timezone.utc)

    @staticmethod
    def parse_hhmm(s: str) -> time:
        h, m = s.split(":")
        return time(int(h), int(m))

    _parse_hhmm = parse_hhmm

    def day_of_week_utc(self, dt_utc: datetime) -> Literal[
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
    ]:
        names: tuple[
            Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
            ...,
        ] = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
        return names[dt_utc.weekday()]

    def seconds_until(self, target_utc: datetime) -> float:
        now = self.now_utc()
        return max(0.0, (target_utc - now).total_seconds())

    def add_minutes(self, dt_utc: datetime, minutes: float) -> datetime:
        return dt_utc + timedelta(minutes=minutes)
