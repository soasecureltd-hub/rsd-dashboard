from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from agent.schedule import is_armed

LAGOS = ZoneInfo("Africa/Lagos")   # UTC+1, no DST


def lagos(h, m):
    return datetime(2026, 11, 30, h, m, tzinfo=LAGOS).astimezone(timezone.utc)


def test_no_hours_always_armed():
    assert is_armed(None, lagos(12, 0), LAGOS)


@pytest.mark.parametrize("h,m,armed", [(23, 30, True), (5, 59, True), (6, 0, False),
                                       (21, 59, False), (22, 0, True), (0, 0, True)])
def test_window_wrapping_midnight(h, m, armed):
    assert is_armed(("22:00", "06:00"), lagos(h, m), LAGOS) is armed


@pytest.mark.parametrize("h,m,armed", [(8, 0, True), (17, 59, True), (18, 0, False), (7, 59, False)])
def test_daytime_window(h, m, armed):
    assert is_armed(("08:00", "18:00"), lagos(h, m), LAGOS) is armed


def test_uses_site_timezone_not_utc():
    # 22:30 UTC is 23:30 in Lagos: inside a 23:00-06:00 window there, not in UTC.
    now = datetime(2026, 11, 30, 22, 30, tzinfo=timezone.utc)
    assert is_armed(("23:00", "06:00"), now, LAGOS)


def test_dst_gap_does_not_raise():
    london = ZoneInfo("Europe/London")
    # Clocks jump 01:00 -> 02:00 on 2026-03-29; 01:30 UTC is 02:30 BST.
    now = datetime(2026, 3, 29, 1, 30, tzinfo=timezone.utc)
    assert is_armed(("01:30", "03:00"), now, london) is True
    assert is_armed(("22:00", "02:00"), now, london) is False
