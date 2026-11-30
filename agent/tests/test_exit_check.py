from datetime import timedelta

import numpy as np
import pytest

from agent.exit_check import ExitMonitor
from agent.tests.helpers import T0, zone

H, W = 360, 640
EXIT = ((0.6, 0.3), (0.9, 0.3), (0.9, 0.9), (0.6, 0.9))


def scene():
    return np.random.default_rng(7).integers(0, 256, (H, W), dtype=np.uint8)


def with_box(img):
    out = img.copy()
    out[int(0.3 * H):int(0.9 * H), int(0.6 * W):int(0.9 * W)] = 0
    return out


def monitor():
    return ExitMonitor("cam", zone(name="Fire exit B", type="exit", points=EXIT), scene())


def at(s):
    return T0 + timedelta(seconds=s)


def test_clear_exit_is_quiet():
    mon = monitor()
    assert all(mon.update(scene(), at(s)) == [] for s in range(60))
    assert mon.blocked is False


def test_exit_blocked_after_threshold_and_cleared():
    mon = monitor()
    for s in range(30):
        assert mon.update(with_box(scene()), at(s)) == []
    events = mon.update(with_box(scene()), at(30))
    assert [(e.type, e.severity, e.zone_name) for e in events] == [("exit_blocked", "attention", "Fire exit B")]
    assert events[0].started_at == at(0)
    assert mon.blocked is True
    for s in range(31, 50):
        assert mon.update(with_box(scene()), at(s)) == []
    cleared = mon.update(scene(), at(50))
    assert [e.type for e in cleared] == ["condition_cleared"]
    assert cleared[0].details["cleared_type"] == "exit_blocked"
    assert cleared[0].details["lasted_seconds"] == pytest.approx(50, abs=0.5)
    assert mon.blocked is False


def test_person_walking_through_exit_not_blocked():
    mon = monitor()
    events = []
    for s in range(5):
        events += mon.update(with_box(scene()), at(s))
    for s in range(5, 60):
        events += mon.update(scene(), at(s))
    assert events == []
