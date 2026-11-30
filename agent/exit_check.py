"""Is an emergency exit clear? Compares the exit zone with a saved clear image."""
from datetime import datetime

import cv2
import numpy as np

from agent.config import ZoneConfig
from agent.health import Episode
from agent.types import Event, new_event

PIXEL_CHANGE = 35          # grey levels
BLOCKED_FRACTION = 0.25    # share of the zone's pixels that changed


def _prep(gray: np.ndarray) -> np.ndarray:
    return cv2.GaussianBlur(gray, (5, 5), 0)


class ExitMonitor:
    def __init__(self, camera_key: str, zone: ZoneConfig, reference_gray: np.ndarray):
        self.camera_key = camera_key
        self.zone = zone
        self._reference = _prep(reference_gray)
        self._mask = self._build_mask(reference_gray.shape)
        self._episode = Episode(zone.threshold_seconds)
        self.blocked = False

    def _build_mask(self, shape) -> np.ndarray:
        h, w = shape[:2]
        mask = np.zeros((h, w), np.uint8)
        pts = np.array([[x * w, y * h] for x, y in self.zone.points], np.int32)
        cv2.fillPoly(mask, [pts], 255)
        return mask > 0

    def changed_fraction(self, gray: np.ndarray) -> float:
        if gray.shape != self._reference.shape:
            gray = cv2.resize(gray, (self._reference.shape[1], self._reference.shape[0]))
        diff = cv2.absdiff(_prep(gray), self._reference)
        zone_px = diff[self._mask]
        return float((zone_px > PIXEL_CHANGE).mean()) if zone_px.size else 0.0

    def update(self, gray: np.ndarray, now: datetime) -> list[Event]:
        is_blocked = self.changed_fraction(gray) > BLOCKED_FRACTION
        events: list[Event] = []

        def make(_cond, started_at):
            events.append(new_event(self.camera_key, "exit_blocked", "attention", self.zone.name,
                                    started_at, {"blocked_seconds": round((now - started_at).total_seconds(), 1)}))
            return "exit_blocked"

        for kind, etype, value in self._episode.step("blocked" if is_blocked else None, None, now, make):
            if kind == "cleared":
                events.append(new_event(self.camera_key, "condition_cleared", "info", self.zone.name, now,
                                        {"cleared_type": etype, "lasted_seconds": round(value, 1)}))
        self.blocked = self._episode.raised is not None
        return events
