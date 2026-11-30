import cv2
import numpy as np

from agent import sources
from agent.config import CameraConfig


def make_clip(path, frames=10, fps=50):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (64, 48))
    for i in range(frames):
        writer.write(np.full((48, 64, 3), i * 20, np.uint8))
    writer.release()


def test_file_source_loops(tmp_path):
    clip = tmp_path / "clip.avi"
    make_clip(clip)
    src = sources.open_source(CameraConfig(key="c", name="C", source=str(clip), loop=True))
    try:
        assert all(src.read() is not None for _ in range(25))
    finally:
        src.close()


def test_file_source_without_loop_ends(tmp_path):
    clip = tmp_path / "clip.avi"
    make_clip(clip, frames=3)
    src = sources.open_source(CameraConfig(key="c", name="C", source=str(clip)))
    frames = [src.read() for _ in range(5)]
    src.close()
    assert sum(f is not None for f in frames) == 3


class FlakyCapture:
    """The first two connection attempts fail; later ones deliver frames."""
    opened = 0

    def __init__(self, *_args, **_kw):
        FlakyCapture.opened += 1
        self.ok = FlakyCapture.opened > 2

    def isOpened(self):
        return self.ok

    def read(self):
        return (True, np.zeros((48, 64, 3), np.uint8)) if self.ok else (False, None)

    def set(self, *_a):
        return True

    def release(self):
        pass


def test_rtsp_source_returns_none_while_down(monkeypatch):
    FlakyCapture.opened = 0
    monkeypatch.setattr(sources.cv2, "VideoCapture", FlakyCapture)
    monkeypatch.setattr(sources, "RECONNECT_SECONDS", 0)
    src = sources.open_source(CameraConfig(key="c", name="C", source="rtsp://cam.local/stream"))
    results = [src.read() for _ in range(3)]
    assert results[0] is None
    assert results[-1] is not None
