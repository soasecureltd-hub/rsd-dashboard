import cv2
import numpy as np

from agent.snapshot import render_snapshot
from agent.tests.helpers import zone
from agent.types import Track


def test_snapshot_is_small_jpeg():
    frame = np.random.default_rng(0).integers(0, 256, (1080, 1920, 3), dtype=np.uint8)
    frame = cv2.GaussianBlur(frame, (9, 9), 0)
    jpeg = render_snapshot(frame, [Track(3, (100, 100, 300, 600), 0.9)], [zone()], highlight_zone="z")
    assert jpeg[:2] == b"\xff\xd8"
    decoded = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    assert decoded.shape[1] == 1280
    assert len(jpeg) < 300_000


def test_small_frames_are_not_upscaled():
    frame = np.zeros((360, 640, 3), np.uint8)
    decoded = cv2.imdecode(np.frombuffer(render_snapshot(frame, [], [], None), np.uint8), cv2.IMREAD_COLOR)
    assert decoded.shape[:2] == (360, 640)
