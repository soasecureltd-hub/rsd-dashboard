"""agent.yaml loading and validation.

Zones for a camera may also live in ``zones/<camera key>.json`` next to the
YAML file (written by ``python -m agent.draw_zones``); they are loaded first
and any inline zones are appended.
"""
import json
import os
import re
from pathlib import Path
from typing import Literal, Optional, Union
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ZoneType = Literal["restricted", "loiter", "exit", "count_line", "capacity"]
DEFAULT_THRESHOLDS = {"loiter": 60.0, "exit": 30.0}
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_CAMERA_KEY = re.compile(r"^[a-z0-9_-]{1,40}$")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ZoneConfig(_Model):
    name: str = Field(min_length=1, max_length=80)
    type: ZoneType
    points: list[tuple[float, float]]
    active_hours: Optional[tuple[str, str]] = None
    threshold_seconds: Optional[float] = Field(default=None, gt=0)
    max_people: Optional[int] = Field(default=None, ge=0)

    @field_validator("points")
    @classmethod
    def _in_unit_square(cls, points):
        for x, y in points:
            if not (0 <= x <= 1 and 0 <= y <= 1):
                raise ValueError("zone points must be between 0 and 1 (fractions of the frame)")
        return points

    @field_validator("active_hours")
    @classmethod
    def _hours(cls, hours):
        if hours is not None:
            for h in hours:
                if not _HHMM.match(h):
                    raise ValueError(f"active_hours must be HH:MM, got {h!r}")
        return hours

    @model_validator(mode="after")
    def _shape_and_defaults(self):
        if self.type == "count_line":
            if len(self.points) != 2:
                raise ValueError("a count_line zone needs exactly 2 points")
        elif len(self.points) < 3:
            raise ValueError(f"a {self.type} zone needs at least 3 points")
        if self.type == "capacity" and self.max_people is None:
            raise ValueError("a capacity zone needs max_people")
        if self.threshold_seconds is None and self.type in DEFAULT_THRESHOLDS:
            self.threshold_seconds = DEFAULT_THRESHOLDS[self.type]
        return self


class CameraConfig(_Model):
    key: str
    name: str
    source: Union[int, str]
    loop: bool = False
    zones: list[ZoneConfig] = []
    reference_image: Optional[Path] = None
    expect: list[str] = []          # demo acceptance only; ignored by the agent

    @field_validator("key")
    @classmethod
    def _key(cls, key):
        if not _CAMERA_KEY.match(key):
            raise ValueError("camera key must be lowercase letters, digits, - or _ (max 40)")
        return key

    @model_validator(mode="after")
    def _exit_needs_reference(self):
        names = [z.name for z in self.zones]
        if len(names) != len(set(names)):
            raise ValueError(f"camera {self.key}: zone names must be unique")
        if any(z.type == "exit" for z in self.zones) and self.reference_image is None:
            raise ValueError(f"camera {self.key}: exit zones need a reference_image "
                             "(draw zones with python -m agent.draw_zones)")
        return self


class ModelConfig(_Model):
    path: Path
    input_size: int = 640
    score_threshold: float = Field(default=0.5, gt=0, lt=1)


class AgentConfig(_Model):
    backend_url: str
    agent_key: str = ""
    timezone: str
    facility_name: Optional[str] = None
    process_fps: float = Field(default=5, gt=0, le=30)
    process_width: int = Field(default=640, ge=160)
    cooldown_seconds: int = Field(default=300, ge=0)
    # Demo only: open-hours checks behave as if it were this hour at the site
    # (timestamps stay real), so night-only zones work in a daytime demo.
    simulate_hour: Optional[int] = Field(default=None, ge=0, le=23)
    outbox_path: Path = Path("outbox.db")
    model: ModelConfig
    cameras: list[CameraConfig] = Field(min_length=1)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, tz):
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"unknown timezone {tz!r} (use an IANA name like Africa/Lagos)")
        return tz

    @field_validator("backend_url")
    @classmethod
    def _url(cls, url):
        return url.rstrip("/")

    @model_validator(mode="after")
    def _unique_cameras(self):
        keys = [c.key for c in self.cameras]
        if len(keys) != len(set(keys)):
            raise ValueError("camera keys must be unique")
        return self

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


def _resolve(base: Path, value):
    if value is None or value == "":
        return value
    p = Path(value)
    return p if p.is_absolute() else base / p


def load_config(path: Path) -> AgentConfig:
    path = Path(path)
    base = path.parent
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    if not raw.get("agent_key"):
        raw["agent_key"] = os.environ.get("RSD_AGENT_KEY", "")
    if isinstance(raw.get("model"), dict) and "path" in raw["model"]:
        raw["model"]["path"] = _resolve(base, raw["model"]["path"])
    raw["outbox_path"] = _resolve(base, raw.get("outbox_path", "outbox.db"))

    for cam in raw.get("cameras") or []:
        if not isinstance(cam, dict):
            continue
        zones_file = base / "zones" / f"{cam.get('key')}.json"
        if zones_file.is_file():
            stored = json.loads(zones_file.read_text(encoding="utf-8"))
            cam["zones"] = list(stored.get("zones", [])) + list(cam.get("zones") or [])
            if stored.get("reference_image") and not cam.get("reference_image"):
                cam["reference_image"] = zones_file.parent / stored["reference_image"]
        if cam.get("reference_image"):
            cam["reference_image"] = _resolve(base, cam["reference_image"])
        src = cam.get("source")
        if isinstance(src, str) and not src.isdigit() and "://" not in src:
            cam["source"] = str(_resolve(base, src))
    return AgentConfig.model_validate(raw)
