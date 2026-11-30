"""Request/response models for the camera agent and Live monitoring APIs."""
import json
from datetime import datetime
from typing import Annotated, Any, Dict, List, Literal, Optional

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator

# Must match agent/types.py EVENT_TYPES and SEVERITIES.
EVENT_TYPES = (
    "intrusion", "loitering", "exit_blocked", "over_capacity",
    "camera_offline", "camera_covered", "camera_blurred", "camera_moved",
    "condition_cleared",
)
EventType = Literal[EVENT_TYPES]
Severity = Literal["info", "attention", "urgent"]
CameraStatus = Literal["healthy", "offline", "covered", "blurred", "moved"]
CameraKey = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{1,40}$")]
FacilityName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
MAX_JSON_BYTES = 8000


def _small_json(value, what: str):
    if len(json.dumps(value)) > MAX_JSON_BYTES:
        raise ValueError(f"{what} is too large")
    return value


# ── agent registration (dashboard) ───────────────────────────────────────────

class AgentCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    facility_name: Optional[FacilityName] = None

    @field_validator("facility_name")
    @classmethod
    def _blank_is_none(cls, v):
        return v or None


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    facility_name: Optional[str]
    key_prefix: str
    created_at: datetime
    last_seen_at: Optional[datetime] = None
    revoked: bool = False


class AgentCreated(AgentOut):
    key: str        # shown once


class AgentListItem(AgentOut):
    online: bool
    camera_count: int


# ── agent -> backend ──────────────────────────────────────────────────────────

class CameraReportIn(BaseModel):
    key: CameraKey
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    status: CameraStatus
    health: Dict[str, Any] = {}
    zones: List[Dict[str, Any]] = Field(default=[], max_length=50)
    counts: Dict[str, Any] = {}
    occupancy: Dict[str, Any] = {}

    @field_validator("health", "zones", "counts", "occupancy")
    @classmethod
    def _bounded(cls, v, info):
        return _small_json(v, info.field_name)


class HeartbeatIn(BaseModel):
    agent_version: Annotated[str, StringConstraints(max_length=40)]
    facility_name: Optional[FacilityName] = None
    sent_at: AwareDatetime
    cameras: List[CameraReportIn] = Field(default=[], max_length=16)


class EventIn(BaseModel):
    event_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
    camera_key: CameraKey
    type: EventType
    severity: Severity
    zone_name: Optional[Annotated[str, StringConstraints(max_length=80)]] = None
    started_at: AwareDatetime
    details: Dict[str, Any] = {}

    @field_validator("details")
    @classmethod
    def _bounded(cls, v):
        return _small_json(v, "details")


class EventAccepted(BaseModel):
    id: int
    duplicate: bool


# ── dashboard reads ───────────────────────────────────────────────────────────

class CameraOut(BaseModel):
    id: int
    agent_id: int
    agent_name: str
    facility_name: Optional[str]
    agent_online: bool
    camera_key: str
    name: str
    status: Optional[str]
    health: Dict[str, Any]
    zones: List[Dict[str, Any]]
    counts: Dict[str, Any]
    occupancy: Dict[str, Any]
    updated_at: Optional[datetime]
    last_snapshot_event_id: Optional[int]


class EventOut(BaseModel):
    id: int
    camera_id: int
    camera_name: str
    agent_name: str
    type: str
    severity: str
    zone_name: Optional[str]
    started_at: datetime
    details: Dict[str, Any]
    has_snapshot: bool
    acknowledged_at: Optional[datetime]


# ── camera evidence ───────────────────────────────────────────────────────────

class EvidenceFinding(BaseModel):
    severity: Literal["urgent", "attention"]
    headline: str
    why: str
    action: str


class EvidenceSuggestion(BaseModel):
    section: str
    field: str
    label: str
    current: Any
    suggested: Any
    reason: str


class EvidenceOut(BaseModel):
    has_cameras: bool
    days: int
    cameras_total: int
    healthy_share: Optional[float]
    observed_hours: float
    counts: Dict[str, int]
    findings: List[EvidenceFinding]
    suggestions: List[EvidenceSuggestion]
