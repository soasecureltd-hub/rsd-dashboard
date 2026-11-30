"""Plain data passed between the agent's stages."""
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

Box = tuple[float, float, float, float]   # x1, y1, x2, y2 in processed-frame pixels

EVENT_TYPES = (
    "intrusion", "loitering", "exit_blocked", "over_capacity",
    "camera_offline", "camera_covered", "camera_blurred", "camera_moved",
    "condition_cleared",
)
SEVERITIES = ("info", "attention", "urgent")


@dataclass(frozen=True)
class Detection:
    box: Box
    score: float


@dataclass(frozen=True)
class Track:
    track_id: int
    box: Box
    score: float


@dataclass
class Event:
    event_id: str                 # uuid4 hex; also the upload idempotency key
    camera_key: str
    type: str
    severity: str
    zone_name: Optional[str]
    started_at: datetime          # timezone-aware UTC
    details: dict = field(default_factory=dict)
    snapshot_jpeg: Optional[bytes] = None


def new_event(camera_key: str, type: str, severity: str, zone_name: Optional[str],
              started_at: datetime, details: Optional[dict] = None) -> Event:
    if type not in EVENT_TYPES:
        raise ValueError(f"unknown event type {type!r}")
    if severity not in SEVERITIES:
        raise ValueError(f"unknown severity {severity!r}")
    return Event(uuid.uuid4().hex, camera_key, type, severity, zone_name, started_at,
                 dict(details or {}))
