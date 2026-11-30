from datetime import timedelta

import cv2
import numpy as np
import pytest

from agent.health import HealthMonitor, frame_metrics, scene_similarity
from agent.tests.helpers import T0

H, W = 360, 640


def scene(seed=1):
    """Large random blocks (like objects) plus fine noise (like texture)."""
    rng = np.random.default_rng(seed)
    blocks = cv2.resize(rng.integers(0, 256, (18, 32), dtype=np.uint8), (W, H),
                        interpolation=cv2.INTER_NEAREST).astype(np.int16)
    noise = rng.integers(-30, 31, (H, W), dtype=np.int16)
    return np.clip(blocks + noise, 0, 255).astype(np.uint8)


def black():
    return np.zeros((H, W), np.uint8)


def blurred(img):
    return cv2.GaussianBlur(img, (31, 31), 0)


def shifted(img):
    return np.roll(img, int(W * 0.4), axis=1)


def feed(mon, frame_fn, start, seconds, step=1.0):
    events = []
    t = 0.0
    while t <= seconds + 1e-9:
        events += mon.update(frame_fn(), start + timedelta(seconds=t))
        t += step
    return events


def test_metrics_on_generated_images():
    assert frame_metrics(black()).brightness < 25
    assert frame_metrics(blurred(scene())).sharpness < frame_metrics(scene()).sharpness


def test_similarity_identical_is_high_shifted_is_low():
    ref = scene()
    assert scene_similarity(ref, ref) > 0.95
    assert scene_similarity(shifted(ref), ref) < 0.5


def test_healthy_scene_raises_nothing():
    mon = HealthMonitor("cam", scene())
    assert feed(mon, scene, T0, 60) == []
    assert mon.status == "healthy"


def test_covered_needs_fifteen_seconds():
    mon = HealthMonitor("cam", None)
    assert feed(mon, black, T0, 14) == []
    events = mon.update(black(), T0 + timedelta(seconds=15))
    assert [(e.type, e.severity) for e in events] == [("camera_covered", "attention")]
    assert feed(mon, black, T0 + timedelta(seconds=16), 30) == []
    assert mon.status == "covered"


def test_offline_then_restored():
    mon = HealthMonitor("cam", None)
    mon.update(scene(), T0)
    events = feed(mon, lambda: None, T0 + timedelta(seconds=1), 15)
    assert [(e.type, e.severity) for e in events] == [("camera_offline", "urgent")]
    assert mon.status == "offline"
    cleared = mon.update(scene(), T0 + timedelta(seconds=17))
    assert [e.type for e in cleared] == ["condition_cleared"]
    assert cleared[0].details["cleared_type"] == "camera_offline"
    assert cleared[0].details["lasted_seconds"] >= 16
    assert cleared[0].severity == "info"
    assert mon.status == "healthy"


def test_priority_covered_over_blurred():
    mon = HealthMonitor("cam", scene())
    events = feed(mon, black, T0, 20)
    assert [e.type for e in events] == ["camera_covered"]


def test_blurred_detected():
    mon = HealthMonitor("cam", scene())
    events = feed(mon, lambda: blurred(scene()), T0, 20)
    assert [e.type for e in events] == ["camera_blurred"]


@pytest.mark.parametrize("with_reference,expected", [(False, []), (True, ["camera_moved"])])
def test_moved_only_with_reference(with_reference, expected):
    ref = scene()
    mon = HealthMonitor("cam", ref if with_reference else None)
    events = feed(mon, lambda: shifted(ref), T0, 20)
    assert [e.type for e in events] == expected


def test_report_shape():
    mon = HealthMonitor("cam", scene())
    mon.update(scene(), T0)
    mon.fps = 4.8
    report = mon.report()
    assert set(report) == {"status", "brightness", "contrast", "sharpness", "similarity", "fps"}
    assert report["status"] == "healthy" and report["fps"] == 4.8


def test_offline_then_covered_is_reported():
    """A camera that comes back covered must not keep showing Offline."""
    mon = HealthMonitor("cam", None)
    mon.update(scene(), T0)
    events = feed(mon, lambda: None, T0 + timedelta(seconds=1), 15)
    events += feed(mon, black, T0 + timedelta(seconds=17), 16)
    assert [e.type for e in events] == ["camera_offline", "condition_cleared", "camera_covered"]
    assert events[1].details["cleared_type"] == "camera_offline"
    assert mon.status == "covered"
