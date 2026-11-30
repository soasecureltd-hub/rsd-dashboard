"""One thread per camera: frame -> detect -> track -> rules/health -> events."""
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Optional

import cv2
import numpy as np

from agent.config import AgentConfig, CameraConfig
from agent.detector import Detector
from agent.exit_check import ExitMonitor
from agent.health import HealthMonitor
from agent.rules import RuleEngine
from agent.snapshot import annotate, render_snapshot
from agent.sources import FrameSource, open_source
from agent.tracking import PersonTracker
from agent.types import Event, Track

log = logging.getLogger(__name__)
HEALTH_EVERY = 1.0     # seconds between health / exit checks


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CameraWorker(threading.Thread):
    def __init__(self, camera: CameraConfig, cfg: AgentConfig, detector: Detector,
                 sink: Callable[[Event], None], source: Optional[FrameSource] = None,
                 clock: Callable[[], datetime] = utc_now, preview: bool = False):
        super().__init__(name=f"camera-{camera.key}", daemon=True)
        self.camera, self.cfg, self.detector, self.sink = camera, cfg, detector, sink
        self.clock = clock
        self.preview = preview
        self._source = source
        self._stop = threading.Event()
        self.tracker = PersonTracker(frame_rate=cfg.process_fps)
        self.rules: Optional[RuleEngine] = None        # built on the first frame (needs its size)
        self.health = HealthMonitor(camera.key, None)
        self.exits: list[ExitMonitor] = []
        self.latest_preview: Optional[np.ndarray] = None
        self._interval = 1.0 / cfg.process_fps
        self._last_processed: Optional[datetime] = None
        self._last_health: Optional[datetime] = None
        self._processed_times: list[datetime] = []
        self._tracks: list[Track] = []

    # ── setup on first frame ──────────────────────────────────────────────────
    def _init_for(self, frame: np.ndarray) -> None:
        h, w = frame.shape[:2]
        self.rules = RuleEngine(self.camera.key, self.camera.zones, self.cfg.tz,
                                self.cfg.cooldown_seconds, (w, h), self.cfg.simulate_hour)
        ref_path = self.camera.reference_image
        if ref_path is not None:
            ref = cv2.imread(str(ref_path), cv2.IMREAD_GRAYSCALE)
            if ref is None:
                log.warning("camera %s: reference image %s not readable; exit and "
                            "camera-moved checks are off", self.camera.key, ref_path)
                return
            ref = cv2.resize(ref, (w, h), interpolation=cv2.INTER_AREA)
            self.health.set_reference(ref)
            self.exits = [ExitMonitor(self.camera.key, z, ref)
                          for z in self.camera.zones if z.type == "exit"]

    def _scaled(self, frame: np.ndarray) -> np.ndarray:
        h, w = frame.shape[:2]
        target = self.cfg.process_width
        if w == target:
            return frame
        return cv2.resize(frame, (target, int(h * target / w)), interpolation=cv2.INTER_AREA)

    # ── one iteration ─────────────────────────────────────────────────────────
    def step(self) -> None:
        if self._source is None:
            self._source = open_source(self.camera)
        now = self.clock()
        raw = self._source.read()
        events: list[Event] = []
        if raw is None:
            events += self.health.update(None, now)
            self._emit(events, None)
            return
        if self._last_processed is not None and \
                (now - self._last_processed).total_seconds() < self._interval - 1e-6:
            return
        self._last_processed = now
        frame = self._scaled(raw)
        if self.rules is None:
            self._init_for(frame)

        self._tracks = self.tracker.update(self.detector.detect(frame))
        events += self.rules.update(self._tracks, now)

        if self._last_health is None or (now - self._last_health).total_seconds() >= HEALTH_EVERY - 1e-6:
            self._last_health = now
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            events += self.health.update(gray, now)
            # A covered, blurred or moved camera would make every exit look blocked.
            if self.health.status == "healthy":
                for ex in self.exits:
                    events += ex.update(gray, now)

        self._processed_times = [t for t in self._processed_times
                                 if (now - t).total_seconds() < 5.0] + [now]
        if len(self._processed_times) > 1:
            span = (self._processed_times[-1] - self._processed_times[0]).total_seconds()
            self.health.fps = (len(self._processed_times) - 1) / span if span > 0 else 0.0
        if self.preview:
            self.latest_preview = annotate(frame, self._tracks, self.camera.zones)
        self._emit(events, frame)

    def _emit(self, events: list[Event], frame: Optional[np.ndarray]) -> None:
        for event in events:
            if frame is not None and event.type != "condition_cleared":
                event.snapshot_jpeg = render_snapshot(frame, self._tracks, self.camera.zones, event.zone_name)
            log.info("camera %s: %s %s %s", self.camera.key, event.severity, event.type, event.zone_name or "")
            self.sink(event)

    def safe_step(self) -> None:
        try:
            self.step()
        except Exception:                                # noqa: BLE001 - keep the camera alive
            log.exception("camera %s: error while processing a frame", self.camera.key)
            time.sleep(0.5)

    # ── thread ────────────────────────────────────────────────────────────────
    def run(self) -> None:
        while not self._stop.is_set():
            before = time.monotonic()
            self.safe_step()
            if self.health.status == "offline" or time.monotonic() - before < 0.005:
                time.sleep(0.05)                         # don't spin while a camera is down
        if self._source is not None:
            self._source.close()

    def stop(self) -> None:
        self._stop.set()

    def report(self) -> dict:
        health = self.health.report()
        health["blocked_exits"] = [ex.zone.name for ex in self.exits if ex.blocked]
        return {
            "key": self.camera.key,
            "name": self.camera.name,
            "status": health["status"],
            "health": health,
            "zones": [{"name": z.name, "type": z.type, "points": [list(p) for p in z.points]}
                      for z in self.camera.zones],
            "counts": dict(self.rules.counts) if self.rules else
                      {z.name: {"in": 0, "out": 0} for z in self.camera.zones if z.type == "count_line"},
            "occupancy": dict(self.rules.occupancy) if self.rules else {},
        }
