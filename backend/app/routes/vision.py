"""Live monitoring API for the dashboard (logged-in users; owner-only, like assessments)."""
from datetime import timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app import crud, models, vision_crud
from app.db import get_db
from app.dependencies import get_current_user
from app.services.vision_evidence import build_evidence
from app.vision_schemas import (AgentCreate, AgentCreated, AgentListItem, CameraOut, EventOut, EvidenceOut,
                                EventType)

router = APIRouter(prefix="/api/vision", tags=["live monitoring"])
# Internal bookkeeping kept in health_json that the dashboard doesn't need.
_PRIVATE_HEALTH_KEYS = {"daily", "last_heartbeat_at"}


# ── agents ────────────────────────────────────────────────────────────────────

@router.post("/agents", response_model=AgentCreated, status_code=status.HTTP_201_CREATED)
def create_agent(body: AgentCreate, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    agent, key = vision_crud.create_agent(db, user.id, body.name, body.facility_name)
    return AgentCreated(id=agent.id, name=agent.name, facility_name=agent.facility_name,
                        key_prefix=agent.key_prefix, created_at=agent.created_at,
                        last_seen_at=agent.last_seen_at, revoked=agent.revoked, key=key)


@router.get("/agents", response_model=List[AgentListItem])
def list_agents(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = vision_crud.utc_now()
    return [AgentListItem(id=a.id, name=a.name, facility_name=a.facility_name, key_prefix=a.key_prefix,
                          created_at=a.created_at, last_seen_at=a.last_seen_at, revoked=a.revoked,
                          online=vision_crud.is_online(a, now), camera_count=n)
            for a, n in vision_crud.list_agents(db, user.id)]


def _own_agent(db: Session, user: models.User, agent_id: int) -> models.VisionAgent:
    agent = db.get(models.VisionAgent, agent_id)
    if agent is None or agent.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    return agent


@router.delete("/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_agent(agent_id: int, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Revoke an agent key. Its cameras and events are kept."""
    agent = _own_agent(db, user, agent_id)
    agent.revoked = True
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── cameras ───────────────────────────────────────────────────────────────────

@router.get("/cameras", response_model=List[CameraOut])
def list_cameras(agent_id: Optional[int] = None, user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    now = vision_crud.utc_now()
    return [CameraOut(
        id=c.id, agent_id=a.id, agent_name=a.name, facility_name=a.facility_name,
        agent_online=vision_crud.is_online(a, now), camera_key=c.camera_key, name=c.name,
        status=c.status,
        health={k: v for k, v in (c.health_json or {}).items() if k not in _PRIVATE_HEALTH_KEYS},
        zones=c.zones_json or [], counts=c.counts_json or {}, occupancy=c.occupancy_json or {},
        updated_at=c.updated_at, last_snapshot_event_id=c.last_snapshot_event_id,
    ) for c, a in vision_crud.list_cameras(db, user.id, agent_id)]


# ── events ────────────────────────────────────────────────────────────────────

def _event_out(event: models.VisionEvent, camera_name: str, agent_name: str, has_snapshot: bool) -> EventOut:
    return EventOut(id=event.id, camera_id=event.camera_id, camera_name=camera_name, agent_name=agent_name,
                    type=event.type, severity=event.severity, zone_name=event.zone_name,
                    started_at=vision_crud.aware(event.started_at), details=event.details_json or {},
                    has_snapshot=bool(has_snapshot),
                    acknowledged_at=vision_crud.aware(event.acknowledged_at))


@router.get("/events", response_model=List[EventOut])
def list_events(after_id: Optional[int] = None, before_id: Optional[int] = None,
                type: Optional[EventType] = None, camera_id: Optional[int] = None,
                limit: int = Query(50, ge=1, le=100),
                user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Newest first. Poll with after_id (newest id you have); page back with before_id."""
    rows = vision_crud.list_events(db, user.id, after_id=after_id, before_id=before_id,
                                   type=type, camera_id=camera_id, limit=limit)
    return [_event_out(*row) for row in rows]


def _own_event(db: Session, user: models.User, event_id: int):
    row = vision_crud.get_owned_event(db, user.id, event_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    return row


@router.get("/events/{event_id}/snapshot")
def get_snapshot(event_id: int, user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    event, _, _, has_snapshot = _own_event(db, user, event_id)
    if not has_snapshot:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No snapshot for this event")
    return Response(content=event.snapshot, media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=3600"})


@router.post("/events/{event_id}/ack", response_model=EventOut)
def acknowledge_event(event_id: int, user: models.User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    event, camera_name, agent_name, has_snapshot = _own_event(db, user, event_id)
    return _event_out(vision_crud.acknowledge(db, event, vision_crud.utc_now()), camera_name, agent_name,
                      has_snapshot)


# ── camera evidence for an assessment ─────────────────────────────────────────

@router.get("/evidence/{assessment_id}", response_model=EvidenceOut)
def camera_evidence(assessment_id: int, user: models.User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    """What this facility's cameras saw over the last 7 days, as findings and suggested answers."""
    assessment = crud.get_assessment(db, assessment_id, user_id=user.id)
    if assessment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Assessment not found")
    now = vision_crud.utc_now()
    days = 7
    cameras, events = vision_crud.evidence_inputs(db, user.id, assessment.facility_name,
                                                  now - timedelta(days=days))
    return build_evidence(assessment.input_data or {}, cameras, events, now, days)
