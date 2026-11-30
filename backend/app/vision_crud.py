"""Database access for camera agents, cameras and events."""
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Tuple

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models
from app.security import generate_agent_key, hash_agent_key
from app.vision_schemas import EventIn, HeartbeatIn

SNAPSHOT_CAP = 500            # newest snapshots kept per agent
HEARTBEAT_GAP_CAP = 120       # seconds of observed time one heartbeat can add
BUCKET_DAYS = 14


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: Optional[datetime]) -> Optional[datetime]:
    """SQLite returns naive datetimes; everything stored is UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


# ── agents ────────────────────────────────────────────────────────────────────

def create_agent(db: Session, user_id: int, name: str,
                 facility_name: Optional[str]) -> Tuple[models.VisionAgent, str]:
    key, key_hash, prefix = generate_agent_key()
    agent = models.VisionAgent(user_id=user_id, name=name, facility_name=facility_name,
                               key_hash=key_hash, key_prefix=prefix, revoked=False)
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent, key


def agent_by_key(db: Session, key: str) -> Optional[models.VisionAgent]:
    return db.scalar(select(models.VisionAgent).where(models.VisionAgent.key_hash == hash_agent_key(key)))


def touch_agent(db: Session, agent: models.VisionAgent, now: datetime) -> None:
    agent.last_seen_at = now
    db.commit()


# ── cameras ───────────────────────────────────────────────────────────────────

def _camera(db: Session, agent: models.VisionAgent, camera_key: str) -> models.VisionCamera:
    cam = db.scalar(select(models.VisionCamera).where(
        models.VisionCamera.agent_id == agent.id, models.VisionCamera.camera_key == camera_key))
    if cam is None:
        cam = models.VisionCamera(agent_id=agent.id, camera_key=camera_key, name=camera_key,
                                  zones_json=[], health_json={}, counts_json={}, occupancy_json={})
        db.add(cam)
        db.flush()
    return cam


def _add_observed_time(health: dict, previous: Optional[datetime], status: str, now: datetime) -> dict:
    """Accumulate camera-time per UTC day: observed always, healthy when healthy."""
    daily = dict(health.get("daily") or {})
    if previous is not None:
        elapsed = max(0.0, min((now - previous).total_seconds(), HEARTBEAT_GAP_CAP))
        day = daily.setdefault(now.date().isoformat(), {"observed": 0, "healthy": 0})
        day = dict(day)
        day["observed"] = round(day["observed"] + elapsed, 1)
        if status == "healthy":
            day["healthy"] = round(day["healthy"] + elapsed, 1)
        daily[now.date().isoformat()] = day
    oldest = (now.date() - timedelta(days=BUCKET_DAYS - 1)).isoformat()
    return {k: v for k, v in sorted(daily.items()) if k >= oldest}


def record_heartbeat(db: Session, agent: models.VisionAgent, payload: HeartbeatIn, now: datetime) -> None:
    agent.agent_version = payload.agent_version
    agent.last_seen_at = now
    for report in payload.cameras:
        cam = _camera(db, agent, report.key)
        old = dict(cam.health_json or {})
        previous = old.get("last_heartbeat_at")
        previous = datetime.fromisoformat(previous) if previous else None
        health = dict(report.health)
        health["daily"] = _add_observed_time(old, previous, report.status, now)
        health["last_heartbeat_at"] = now.isoformat()
        cam.name = report.name
        cam.status = report.status
        cam.health_json = health
        cam.zones_json = report.zones
        cam.counts_json = report.counts
        cam.occupancy_json = report.occupancy
        cam.updated_at = now
    db.commit()


# ── events ────────────────────────────────────────────────────────────────────

def _existing_event(db: Session, agent_id: int, uid: str) -> Optional[models.VisionEvent]:
    return db.scalar(select(models.VisionEvent).where(
        models.VisionEvent.agent_id == agent_id, models.VisionEvent.event_uid == uid))


def _enforce_snapshot_cap(db: Session, agent_id: int) -> None:
    keep = select(models.VisionEvent.id).where(
        models.VisionEvent.agent_id == agent_id, models.VisionEvent.snapshot.isnot(None)
    ).order_by(models.VisionEvent.id.desc()).limit(SNAPSHOT_CAP)
    db.execute(update(models.VisionEvent).where(
        models.VisionEvent.agent_id == agent_id,
        models.VisionEvent.snapshot.isnot(None),
        models.VisionEvent.id.not_in(keep.scalar_subquery()),
    ).values(snapshot=None).execution_options(synchronize_session=False))


def add_event(db: Session, agent: models.VisionAgent, event: EventIn,
              snapshot: Optional[bytes]) -> Tuple[models.VisionEvent, bool]:
    """Store an event. Returns (event, created); a repeated event_id returns the original."""
    existing = _existing_event(db, agent.id, event.event_id)
    if existing is not None:
        return existing, False
    cam = _camera(db, agent, event.camera_key)
    row = models.VisionEvent(
        agent_id=agent.id, camera_id=cam.id, event_uid=event.event_id, type=event.type,
        severity=event.severity, zone_name=event.zone_name,
        started_at=event.started_at.astimezone(timezone.utc), details_json=event.details,
        snapshot=snapshot,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError:            # the same event arrived twice at once
        db.rollback()
        return _existing_event(db, agent.id, event.event_id), False
    if snapshot is not None:
        cam.last_snapshot_event_id = row.id
        _enforce_snapshot_cap(db, agent.id)
    db.commit()
    db.refresh(row)
    return row, True


# ── dashboard reads ───────────────────────────────────────────────────────────
ONLINE_WITHIN = 90            # seconds since last contact
# Whether a photo exists, computed in SQL so the (deferred) bytes are never loaded.
_HAS_SNAPSHOT = models.VisionEvent.snapshot.isnot(None).label("has_snapshot")


def is_online(agent: models.VisionAgent, now: datetime) -> bool:
    seen = aware(agent.last_seen_at)
    return (not agent.revoked) and seen is not None and (now - seen).total_seconds() <= ONLINE_WITHIN


def list_agents(db: Session, user_id: int) -> list:
    agents = db.scalars(select(models.VisionAgent).where(models.VisionAgent.user_id == user_id)
                        .order_by(models.VisionAgent.id.desc())).all()
    counts = dict(db.execute(
        select(models.VisionCamera.agent_id, func.count(models.VisionCamera.id))
        .where(models.VisionCamera.agent_id.in_([a.id for a in agents]))
        .group_by(models.VisionCamera.agent_id)).all()) if agents else {}
    return [(a, counts.get(a.id, 0)) for a in agents]


def list_cameras(db: Session, user_id: int, agent_id: Optional[int] = None) -> list:
    q = (select(models.VisionCamera, models.VisionAgent)
         .join(models.VisionAgent, models.VisionCamera.agent_id == models.VisionAgent.id)
         .where(models.VisionAgent.user_id == user_id, models.VisionAgent.revoked.is_(False))
         .order_by(models.VisionAgent.id, models.VisionCamera.id))
    if agent_id is not None:
        q = q.where(models.VisionAgent.id == agent_id)
    return db.execute(q).all()


def list_events(db: Session, user_id: int, *, after_id: Optional[int] = None,
                before_id: Optional[int] = None, type: Optional[str] = None,
                camera_id: Optional[int] = None, limit: int = 50) -> list:
    q = (select(models.VisionEvent, models.VisionCamera.name, models.VisionAgent.name, _HAS_SNAPSHOT)
         .join(models.VisionCamera, models.VisionEvent.camera_id == models.VisionCamera.id)
         .join(models.VisionAgent, models.VisionEvent.agent_id == models.VisionAgent.id)
         .where(models.VisionAgent.user_id == user_id)
         .order_by(models.VisionEvent.id.desc()).limit(limit))
    if after_id is not None:
        q = q.where(models.VisionEvent.id > after_id)
    if before_id is not None:
        q = q.where(models.VisionEvent.id < before_id)
    if type is not None:
        q = q.where(models.VisionEvent.type == type)
    if camera_id is not None:
        q = q.where(models.VisionEvent.camera_id == camera_id)
    return db.execute(q).all()


def get_owned_event(db: Session, user_id: int, event_id: int):
    """(event, camera name, agent name, has_snapshot) if the event belongs to this user, else None."""
    row = db.execute(
        select(models.VisionEvent, models.VisionCamera.name, models.VisionAgent.name, _HAS_SNAPSHOT)
        .join(models.VisionCamera, models.VisionEvent.camera_id == models.VisionCamera.id)
        .join(models.VisionAgent, models.VisionEvent.agent_id == models.VisionAgent.id)
        .where(models.VisionEvent.id == event_id, models.VisionAgent.user_id == user_id)).first()
    return row


def acknowledge(db: Session, event: models.VisionEvent, now: datetime) -> models.VisionEvent:
    if event.acknowledged_at is None:
        event.acknowledged_at = now
        db.commit()
        db.refresh(event)
    return event


def _facility_key(name: Optional[str]) -> Optional[str]:
    name = (name or "").strip().casefold()
    return name or None


def evidence_inputs(db: Session, user_id: int, facility_name: Optional[str], since: datetime):
    """Cameras and recent events of the user's active agents for this facility."""
    wanted = _facility_key(facility_name)
    agents = [a for a in db.scalars(select(models.VisionAgent).where(
        models.VisionAgent.user_id == user_id, models.VisionAgent.revoked.is_(False)))
        if _facility_key(a.facility_name) == wanted]
    ids = [a.id for a in agents]
    if not ids:
        return [], []
    cameras = db.scalars(select(models.VisionCamera).where(models.VisionCamera.agent_id.in_(ids))).all()
    events = db.scalars(select(models.VisionEvent).where(
        models.VisionEvent.agent_id.in_(ids), models.VisionEvent.started_at >= since)).all()
    return list(cameras), list(events)
