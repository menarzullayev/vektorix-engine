from __future__ import annotations

from datetime import datetime, timezone

import pytest

from scalp.config.models import KillzoneWindow, SilverBulletWindow
from scalp.core.clock import Clock


@pytest.fixture
def clock() -> Clock:
    return Clock(broker_timezone="EET", broker_dst_aware=True)


def test_now_utc_returns_utc(clock: Clock) -> None:
    now = clock.now_utc()
    assert now.tzinfo is not None
    assert now.utcoffset().total_seconds() == 0


def test_broker_to_utc_roundtrip(clock: Clock) -> None:
    utc = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    broker = clock.utc_to_broker(utc)
    back = clock.broker_to_utc(broker)
    assert back == utc


def test_is_in_window_simple(clock: Clock) -> None:
    inside = datetime(2026, 5, 15, 8, 30, tzinfo=timezone.utc)
    outside_before = datetime(2026, 5, 15, 6, 30, tzinfo=timezone.utc)
    outside_after = datetime(2026, 5, 15, 11, 0, tzinfo=timezone.utc)
    assert clock.is_in_window(inside, "07:00", "10:00", "UTC")
    assert not clock.is_in_window(outside_before, "07:00", "10:00", "UTC")
    assert not clock.is_in_window(outside_after, "07:00", "10:00", "UTC")


def test_is_in_window_crosses_midnight(clock: Clock) -> None:
    inside = datetime(2026, 5, 15, 23, 30, tzinfo=timezone.utc)
    inside_late = datetime(2026, 5, 16, 0, 30, tzinfo=timezone.utc)
    outside = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    assert clock.is_in_window(inside, "22:00", "01:00", "UTC")
    assert clock.is_in_window(inside_late, "22:00", "01:00", "UTC")
    assert not clock.is_in_window(outside, "22:00", "01:00", "UTC")


def test_is_in_killzone_respects_tradable(clock: Clock) -> None:
    london = KillzoneWindow(start="07:00", end="10:00", tz="UTC", tradable=True)
    asian = KillzoneWindow(start="00:00", end="06:00", tz="UTC", tradable=False)
    dt = datetime(2026, 5, 15, 8, 0, tzinfo=timezone.utc)
    assert clock.is_in_killzone(dt, london)
    asian_time = datetime(2026, 5, 15, 3, 0, tzinfo=timezone.utc)
    assert not clock.is_in_killzone(asian_time, asian)


def test_silver_bullet_window_ny_dst_aware(clock: Clock) -> None:
    windows = [SilverBulletWindow(start="10:00", end="11:00", tz="America/New_York")]
    summer_match = datetime(2026, 7, 15, 14, 30, tzinfo=timezone.utc)
    assert clock.is_in_silver_bullet(summer_match, windows)
    summer_miss = datetime(2026, 7, 15, 13, 30, tzinfo=timezone.utc)
    assert not clock.is_in_silver_bullet(summer_miss, windows)


def test_floor_to_bar_m5(clock: Clock) -> None:
    dt = datetime(2026, 5, 15, 8, 23, 47, tzinfo=timezone.utc)
    floored = clock.floor_to_bar(dt, 5)
    assert floored == datetime(2026, 5, 15, 8, 20, tzinfo=timezone.utc)


def test_floor_to_bar_h1(clock: Clock) -> None:
    dt = datetime(2026, 5, 15, 8, 23, 47, tzinfo=timezone.utc)
    floored = clock.floor_to_bar(dt, 60)
    assert floored == datetime(2026, 5, 15, 8, 0, tzinfo=timezone.utc)


def test_next_bar_close_m1(clock: Clock) -> None:
    dt = datetime(2026, 5, 15, 8, 23, 47, tzinfo=timezone.utc)
    nxt = clock.next_bar_close(dt, 1)
    assert nxt == datetime(2026, 5, 15, 8, 24, tzinfo=timezone.utc)


def test_day_of_week_utc(clock: Clock) -> None:
    monday = datetime(2026, 5, 11, 12, 0, tzinfo=timezone.utc)
    friday = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    assert clock.day_of_week_utc(monday) == "monday"
    assert clock.day_of_week_utc(friday) == "friday"
