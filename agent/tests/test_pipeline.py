from datetime import timedelta
from pathlib import Path

import cv2
import numpy as np

from agent.config import AgentConfig, CameraConfig, ModelConfig
from agent.detector import FakeDetector
from agent.pipeline import CameraWorker
from agent.tests.helpers import T0, zone
from agent.types import Detection

H, W = 360, 640


def textured():
    rng = np.random.default_rng(3)
    small = rng.integers(0, 256, (18, 32, 3), dtype=np.uint8)
    return cv2.resize(small, (W, H), interpolation=cv2.INTER_NEAREST)


class FakeSource:
    def __init__(self, frames):
        self.frames = frames      # callable(index) -> frame | None
        self.i = 0

    def read(self):
        f = self.frames(self.i)
        self.i += 1
        return f

    def close(self):
        pass


class FakeClock:
    def __init__(self, step=0.2):
        self.t, self.step = T0, timedelta(seconds=step)

    def __call__(self):
        now = self.t
        self.t += self.step
        return now


def config(camera):
    return AgentConfig(backend_url="https://x.test", agent_key="k", timezone="UTC",
                       model=ModelConfig(path=Path("unused.onnx")), cameras=[camera])


def person(x_frac):
    """A person whose feet are at (x_frac, 0.5) of the 640x360 frame."""
    cx, cy = x_frac * W, 0.5 * H
    return Detection((cx - 20, cy - 100, cx + 20, cy), 0.9)


def test_worker_end_to_end_with_fake_detector():
    cam = CameraConfig(key="gate", name="Gate", source=0,
                       zones=[zone(name="Stores", points=((0.5, 0.2), (0.9, 0.2), (0.9, 0.8), (0.5, 0.8)))])
    walk = [0.1, 0.2, 0.3, 0.4, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6]
    det = FakeDetector(lambda i: [person(walk[min(i, len(walk) - 1)])])
    events = []
    worker = CameraWorker(cam, config(cam), det, events.append,
                          source=FakeSource(lambda i: textured()), clock=FakeClock())
    for _ in range(12):
        worker.step()
    assert [e.type for e in events] == ["intrusion"]
    assert events[0].zone_name == "Stores" and events[0].camera_key == "gate"
    assert events[0].snapshot_jpeg[:2] == b"\xff\xd8"


def test_worker_survives_camera_drop():
    cam = CameraConfig(key="gate", name="Gate", source="rtsp://cam/stream")
    # 0.2 s per step: frames for 1 s, nothing for 16 s, then frames again
    frames = lambda i: None if 5 <= i < 85 else textured()  # noqa: E731
    events = []
    worker = CameraWorker(cam, config(cam), FakeDetector(lambda i: []), events.append,
                          source=FakeSource(frames), clock=FakeClock())
    for _ in range(100):
        worker.step()
    assert [e.type for e in events] == ["camera_offline", "condition_cleared"]
    assert events[0].snapshot_jpeg is None or events[0].snapshot_jpeg[:2] == b"\xff\xd8"
    assert events[1].snapshot_jpeg is None
    assert worker.report()["status"] == "healthy"


def test_worker_report_shape():
    cam = CameraConfig(key="gate", name="Gate", source=0,
                       zones=[zone(name="door", type="count_line", points=((0.5, 0.0), (0.5, 1.0)))])
    worker = CameraWorker(cam, config(cam), FakeDetector(lambda i: []), lambda e: None,
                          source=FakeSource(lambda i: textured()), clock=FakeClock())
    worker.step()
    report = worker.report()
    assert report["key"] == "gate" and report["name"] == "Gate"
    assert report["zones"] == [{"name": "door", "type": "count_line", "points": [[0.5, 0.0], [0.5, 1.0]]}]
    assert report["counts"] == {"door": {"in": 0, "out": 0}}
    assert set(report["health"]) >= {"status", "fps", "blocked_exits"}


def test_worker_step_never_raises_on_detector_error():
    cam = CameraConfig(key="gate", name="Gate", source=0)

    def boom(i):
        raise RuntimeError("model crashed")

    worker = CameraWorker(cam, config(cam), FakeDetector(boom), lambda e: None,
                          source=FakeSource(lambda i: textured()), clock=FakeClock())
    worker.safe_step()     # logged, not raised


def test_exit_not_checked_while_camera_covered(tmp_path):
    """Covering the lens is a camera fault, not a blocked fire exit."""
    ref = tmp_path / "ref.png"
    cv2.imwrite(str(ref), textured())
    exit_zone = zone(name="Fire exit", type="exit", points=((0.3, 0.3), (0.7, 0.3), (0.7, 0.9), (0.3, 0.9)))
    cam = CameraConfig(key="gate", name="Gate", source=0, zones=[exit_zone], reference_image=ref)
    frames = lambda i: textured() if i < 5 else np.zeros((H, W, 3), np.uint8)  # noqa: E731
    events = []
    worker = CameraWorker(cam, config(cam), FakeDetector(lambda i: []), events.append,
                          source=FakeSource(frames), clock=FakeClock())
    for _ in range(250):                                   # 50 s, covered from 1 s
        worker.step()
    assert [e.type for e in events] == ["camera_covered"]
