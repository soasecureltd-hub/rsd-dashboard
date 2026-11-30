"""Vision tables: one row per agent event, even if the agent retries."""
from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app import models


def _agent(db, user_id, n):
    a = models.VisionAgent(user_id=user_id, name=f"agent {n}", key_hash=f"{n:064d}", key_prefix="rsda_x")
    db.add(a)
    db.flush()
    cam = models.VisionCamera(agent_id=a.id, camera_key="gate", name="Gate")
    db.add(cam)
    db.flush()
    return a, cam


def _event(agent, cam, uid):
    return models.VisionEvent(agent_id=agent.id, camera_id=cam.id, event_uid=uid, type="intrusion",
                              severity="urgent", started_at=datetime.now(timezone.utc), details_json={})


def test_unique_event_uid_per_agent(db):
    user = models.User(email="a@x.com", hashed_password="h")
    db.add(user)
    db.flush()
    a1, c1 = _agent(db, user.id, 1)
    a2, c2 = _agent(db, user.id, 2)
    db.add(_event(a1, c1, "abc"))
    db.add(_event(a2, c2, "abc"))          # same uid, other agent: fine
    db.commit()
    db.add(_event(a1, c1, "abc"))
    with pytest.raises(IntegrityError):
        db.commit()
