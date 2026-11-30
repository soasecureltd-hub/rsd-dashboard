"""API used by on-site camera agents (authenticated with an agent key, not a login)."""
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import models, vision_crud
from app.db import get_db
from app.dependencies import get_current_agent
from app.vision_schemas import EventAccepted, EventIn, HeartbeatIn

router = APIRouter(prefix="/api/agent", tags=["camera agent"])
MAX_SNAPSHOT_BYTES = 300_000


@router.post("/heartbeat")
def heartbeat(payload: HeartbeatIn, agent: models.VisionAgent = Depends(get_current_agent),
              db: Session = Depends(get_db)):
    vision_crud.record_heartbeat(db, agent, payload, vision_crud.utc_now())
    return {"ok": True}


async def _read_snapshot(snapshot: Optional[UploadFile]) -> Optional[bytes]:
    if snapshot is None:
        return None
    data = await snapshot.read(MAX_SNAPSHOT_BYTES + 1)
    if len(data) > MAX_SNAPSHOT_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Snapshot larger than 300 KB.")
    if not data.startswith(b"\xff\xd8"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Snapshot must be a JPEG.")
    return data


@router.post("/events", response_model=EventAccepted, status_code=status.HTTP_201_CREATED)
async def post_event(response: Response, event: str = Form(...), snapshot: Optional[UploadFile] = File(None),
                     agent: models.VisionAgent = Depends(get_current_agent), db: Session = Depends(get_db)):
    try:
        parsed = EventIn.model_validate_json(event)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_url=False, include_context=False))
    image = await _read_snapshot(snapshot)
    row, created = vision_crud.add_event(db, agent, parsed, image)
    if not created:
        response.status_code = status.HTTP_200_OK
    return EventAccepted(id=row.id, duplicate=not created)
