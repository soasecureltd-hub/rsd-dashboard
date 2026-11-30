"""Where frames come from: a video file (demo clips), a webcam or a network camera."""
import logging
import time
from typing import Optional, Protocol

import cv2
import numpy as np

from agent.config import CameraConfig

log = logging.getLogger(__name__)
RECONNECT_SECONDS = 5.0


class FrameSource(Protocol):
    def read(self) -> Optional[np.ndarray]: ...
    def close(self) -> None: ...


class FileSource:
    """Plays a clip at its own speed (rules use wall-clock time), looping if asked."""

    def __init__(self, path: str, loop: bool, pace: bool = True):
        self.path, self.loop, self.pace = path, loop, pace
        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            raise FileNotFoundError(f"cannot open video {path}")
        fps = self.cap.get(cv2.CAP_PROP_FPS) or 25.0
        self.frame_interval = 1.0 / fps if 0 < fps < 240 else 1 / 25
        self._next = time.monotonic()

    def read(self) -> Optional[np.ndarray]:
        if self.pace:
            wait = self._next - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._next = max(self._next + self.frame_interval, time.monotonic() - 1.0)
        ok, frame = self.cap.read()
        if not ok and self.loop:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self.cap.read()
        return frame if ok else None

    def close(self) -> None:
        self.cap.release()


class LiveSource:
    """Webcam or RTSP/HTTP camera. Never raises: returns None while down and
    reconnects every RECONNECT_SECONDS."""

    def __init__(self, source):
        self.source = source
        self.cap = None
        self._retry_at = 0.0
        self._connect()

    def _connect(self) -> None:
        if self.cap is not None:
            self.cap.release()
        try:
            self.cap = cv2.VideoCapture(self.source)
        except Exception:                               # noqa: BLE001 - driver errors vary
            log.exception("camera %s: open failed", self._name())
            self.cap = None
        if self.cap is None or not self.cap.isOpened():
            log.warning("camera %s: not reachable, retrying in %ss", self._name(), RECONNECT_SECONDS)
            self.cap = None
            self._retry_at = time.monotonic() + RECONNECT_SECONDS

    def _name(self) -> str:
        s = str(self.source)
        return s.split("@")[-1] if "://" in s else s     # never log credentials

    def read(self) -> Optional[np.ndarray]:
        if self.cap is None:
            if time.monotonic() >= self._retry_at:
                self._connect()
            if self.cap is None:
                return None
        ok, frame = self.cap.read()
        if not ok:
            log.warning("camera %s: read failed, reconnecting", self._name())
            self.cap.release()
            self.cap = None
            self._retry_at = time.monotonic() + RECONNECT_SECONDS
            return None
        return frame

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()


def open_source(camera: CameraConfig) -> FrameSource:
    src = camera.source
    if isinstance(src, int):
        return LiveSource(src)
    if "://" in src:
        return LiveSource(src)
    return FileSource(src, camera.loop)
