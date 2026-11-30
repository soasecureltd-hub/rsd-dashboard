"""Camera health: lost feed, covered lens, blur, and a camera that was moved."""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import cv2
import numpy as np

from agent.types import Event, new_event

OFFLINE_AFTER = 15.0          # seconds without a frame
COVERED_BRIGHTNESS = 25.0
COVERED_CONTRAST = 10.0
BLUR_SHARPNESS = 100.0        # absolute floor when there is no reference image
BLUR_RELATIVE = 0.3           # ...or this fraction of the reference's sharpness
MOVED_SIMILARITY = 0.5

CONDITION_EVENT = {
    "offline": ("camera_offline", "urgent"),
    "covered": ("camera_covered", "attention"),
    "blurred": ("camera_blurred", "attention"),
    "moved": ("camera_moved", "attention"),
}


@dataclass(frozen=True)
class FrameMetrics:
    brightness: float
    contrast: float
    sharpness: float


def frame_metrics(gray: np.ndarray) -> FrameMetrics:
    return FrameMetrics(
        brightness=float(gray.mean()),
        contrast=float(gray.std()),
        sharpness=float(cv2.Laplacian(gray, cv2.CV_64F).var()),
    )


def _small(gray: np.ndarray) -> np.ndarray:
    return cv2.GaussianBlur(cv2.resize(gray, (160, 90), interpolation=cv2.INTER_AREA),
                            (5, 5), 0).astype(np.float64)


def scene_similarity(gray: np.ndarray, reference_gray: np.ndarray) -> float:
    """Normalised cross-correlation of small blurred copies, clipped to 0-1."""
    a, b = _small(gray), _small(reference_gray)
    a -= a.mean()
    b -= b.mean()
    denom = np.sqrt((a * a).sum() * (b * b).sum())
    if denom == 0:
        return 0.0
    return float(np.clip((a * b).sum() / denom, 0.0, 1.0))


class Episode:
    """One condition that must persist before it is reported, then reports
    once, and reports again (as condition_cleared) when it ends."""

    def __init__(self, persist_seconds: float):
        self.persist = persist_seconds
        self.pending: Optional[str] = None
        self.pending_since: Optional[datetime] = None
        self.raised: Optional[str] = None       # the event type reported
        self.raised_condition: Optional[str] = None
        self.raised_since: Optional[datetime] = None

    def step(self, condition: Optional[str], since: Optional[datetime], now: datetime,
             make_event, persist: Optional[float] = None) -> list:
        """condition: None when everything is fine. ``make_event(condition, started_at)``
        records the event for a newly confirmed condition and returns its event type.
        Returns [("raised", type, since)] or [("cleared", type, lasted_seconds)] or []."""
        out = []
        if self.raised is not None and condition != self.raised_condition:
            # The old condition ended, either fully or by turning into a different one.
            out.append(("cleared", self.raised, (now - self.raised_since).total_seconds()))
            self.raised = self.raised_condition = self.raised_since = None
        if condition is None:
            self.pending = self.pending_since = None
            return out
        if self.raised is not None:
            return out                           # still the same episode
        if self.pending != condition:
            self.pending, self.pending_since = condition, since or now
        if (now - self.pending_since).total_seconds() >= (self.persist if persist is None else persist):
            event_type = make_event(condition, self.pending_since)
            self.raised, self.raised_since = event_type, self.pending_since
            self.raised_condition = condition
            out.append(("raised", event_type, self.pending_since))
        return out


class HealthMonitor:
    def __init__(self, camera_key: str, reference_gray: Optional[np.ndarray],
                 persist_seconds: float = 15.0):
        self.camera_key = camera_key
        self.reference = reference_gray
        self.ref_sharpness = frame_metrics(reference_gray).sharpness if reference_gray is not None else None
        self.fps = 0.0
        self._episode = Episode(persist_seconds)
        self._last_frame_at: Optional[datetime] = None
        self._metrics: Optional[FrameMetrics] = None
        self._similarity: Optional[float] = None
        self._status = "healthy"

    def set_reference(self, reference_gray: np.ndarray) -> None:
        """Set the clear reference image once the processing frame size is known."""
        self.reference = reference_gray
        self.ref_sharpness = frame_metrics(reference_gray).sharpness

    @property
    def status(self) -> str:
        return self._status

    def _condition(self, gray: np.ndarray) -> Optional[str]:
        m = self._metrics = frame_metrics(gray)
        self._similarity = scene_similarity(gray, self.reference) if self.reference is not None else None
        if m.brightness < COVERED_BRIGHTNESS or m.contrast < COVERED_CONTRAST:
            return "covered"
        floor = BLUR_RELATIVE * self.ref_sharpness if self.ref_sharpness else BLUR_SHARPNESS
        if m.sharpness < floor:
            return "blurred"
        if self._similarity is not None and self._similarity < MOVED_SIMILARITY:
            return "moved"
        return None

    def update(self, gray: Optional[np.ndarray], now: datetime) -> list[Event]:
        if self._last_frame_at is None:
            self._last_frame_at = now
        if gray is None:
            if (now - self._last_frame_at).total_seconds() < OFFLINE_AFTER:
                return []                       # brief gap: no judgement yet
            # Already OFFLINE_AFTER seconds old when first seen: report at once.
            condition, since, persist = "offline", self._last_frame_at, 0.0
        else:
            self._last_frame_at = now
            condition, since, persist = self._condition(gray), None, None

        events: list[Event] = []

        def make(cond, started_at):
            etype, severity = CONDITION_EVENT[cond]
            events.append(new_event(self.camera_key, etype, severity, None, started_at))
            return etype

        results = self._episode.step(condition, since, now, make, persist)

        for kind, etype, value in results:
            if kind == "cleared":
                # Ahead of any newly raised event, so the feed reads in order.
                events.insert(0, new_event(self.camera_key, "condition_cleared", "info", None, now,
                                           {"cleared_type": etype, "lasted_seconds": round(value, 1)}))
        raised = self._episode.raised
        self._status = next((c for c, (t, _) in CONDITION_EVENT.items() if t == raised), "healthy")
        return events

    def report(self) -> dict:
        m = self._metrics
        return {
            "status": self._status,
            "brightness": round(m.brightness, 1) if m else None,
            "contrast": round(m.contrast, 1) if m else None,
            "sharpness": round(m.sharpness, 1) if m else None,
            "similarity": round(self._similarity, 3) if self._similarity is not None else None,
            "fps": round(self.fps, 1),
        }
