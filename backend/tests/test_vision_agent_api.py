"""Agent keys and the agent-facing API (heartbeats, events with snapshots)."""
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app import models, vision_crud
from app.security import hash_agent_key
from app.vision_schemas import HeartbeatIn

JPEG = b"\xff\xd8\xff\xe0" + b"x" * 1000
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 100


def event_body(**over):
    body = {"event_id": uuid.uuid4().hex, "camera_key": "gate", "type": "intrusion",
            "severity": "urgent", "zone_name": "Stores",
            "started_at": "2026-11-30T22:15:00+00:00",
            "details": {"track_id": 4, "armed_by_schedule": True}}
    body.update(over)
    return body


def post_event(client, key, body=None, snapshot=None):
    files = {"event": (None, json.dumps(body or event_body()))}
    if snapshot is not None:
        files["snapshot"] = ("snapshot.jpg", snapshot, "image/jpeg")
    return client.post("/api/agent/events", files=files, headers={"Authorization": f"Bearer {key}"})


def heartbeat(status="healthy", **over):
    body = {"agent_version": "0.1.0", "facility_name": "Warehouse 7",
            "sent_at": datetime.now(timezone.utc).isoformat(),
            "cameras": [{"key": "gate", "name": "Gate", "status": status,
                         "health": {"status": status, "fps": 5.0, "blocked_exits": []},
                         "zones": [{"name": "Stores", "type": "restricted",
                                    "points": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5]]}],
                         "counts": {"door": {"in": 3, "out": 1}}, "occupancy": {"Stores": 0}}]}
    body.update(over)
    return body


# ── keys ──────────────────────────────────────────────────────────────────────

def test_create_agent_returns_key_once(client, make_user, db):
    headers = make_user()
    r = client.post("/api/vision/agents", json={"name": "Site laptop", "facility_name": "  Warehouse 7 "},
                    headers=headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["key"].startswith("rsda_") and len(body["key"]) > 40
    assert body["key_prefix"] == body["key"][:12]
    assert body["facility_name"] == "Warehouse 7"
    stored = db.query(models.VisionAgent).one()
    assert stored.key_hash == hash_agent_key(body["key"])
    assert body["key"] not in (stored.key_hash, stored.key_prefix)


def test_create_agent_needs_login(client):
    assert client.post("/api/vision/agents", json={"name": "x"}).status_code == 401


def test_agent_endpoints_reject_bad_keys(client, make_user, make_agent):
    headers = make_user()
    agent_id, key = make_agent(headers)
    jwt = headers["Authorization"].split()[1]
    for bad in (None, "rsda_wrong", jwt):
        h = {"Authorization": f"Bearer {bad}"} if bad else {}
        assert client.post("/api/agent/heartbeat", json=heartbeat(), headers=h).status_code == 401
    client.delete(f"/api/vision/agents/{agent_id}", headers=headers)
    assert post_event(client, key).status_code == 401


def test_agent_of_inactive_user_rejected(client, make_user, make_agent, db):
    headers = make_user()
    _, key = make_agent(headers)
    user = db.query(models.User).one()
    user.is_active = False
    db.commit()
    assert post_event(client, key).status_code == 401


def test_agent_auth_rate_limited(client):
    h = {"Authorization": "Bearer rsda_guess"}
    codes = [client.post("/api/agent/heartbeat", json=heartbeat(), headers=h).status_code for _ in range(31)]
    assert codes[:30] == [401] * 30
    assert codes[30] == 429


# ── heartbeat ─────────────────────────────────────────────────────────────────

def test_heartbeat_creates_cameras(client, make_user, make_agent, db):
    _, key = make_agent(make_user())
    r = client.post("/api/agent/heartbeat", json=heartbeat(), headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    cam = db.query(models.VisionCamera).one()
    assert (cam.camera_key, cam.name, cam.status) == ("gate", "Gate", "healthy")
    assert cam.zones_json[0]["name"] == "Stores"
    assert cam.counts_json == {"door": {"in": 3, "out": 1}}
    agent = db.query(models.VisionAgent).one()
    assert agent.agent_version == "0.1.0" and agent.last_seen_at is not None


def test_heartbeat_health_buckets(client, make_user, make_agent, db):
    agent_id, _ = make_agent(make_user())
    agent = db.get(models.VisionAgent, agent_id)
    t0 = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
    vision_crud.record_heartbeat(db, agent, HeartbeatIn(**heartbeat()), t0)
    vision_crud.record_heartbeat(db, agent, HeartbeatIn(**heartbeat()), t0 + timedelta(seconds=30))
    day = db.query(models.VisionCamera).one().health_json["daily"]["2026-11-30"]
    assert day == {"observed": 30, "healthy": 30}
    # a 10-minute silence counts at most 120 s; an offline report is observed, not healthy
    vision_crud.record_heartbeat(db, agent, HeartbeatIn(**heartbeat("offline")), t0 + timedelta(minutes=10, seconds=30))
    day = db.query(models.VisionCamera).one().health_json["daily"]["2026-11-30"]
    assert day == {"observed": 150, "healthy": 30}


def test_heartbeat_drops_buckets_older_than_14_days(client, make_user, make_agent, db):
    agent_id, _ = make_agent(make_user())
    agent = db.get(models.VisionAgent, agent_id)
    t0 = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)
    vision_crud.record_heartbeat(db, agent, HeartbeatIn(**heartbeat()), t0)
    vision_crud.record_heartbeat(db, agent, HeartbeatIn(**heartbeat()), t0 + timedelta(seconds=30))
    vision_crud.record_heartbeat(db, agent, HeartbeatIn(**heartbeat()), t0 + timedelta(days=20))
    assert list(db.query(models.VisionCamera).one().health_json["daily"]) == ["2026-11-21"]


# ── events ────────────────────────────────────────────────────────────────────

def test_event_with_snapshot_stored(client, make_user, make_agent, db):
    _, key = make_agent(make_user())
    r = post_event(client, key, snapshot=JPEG)
    assert r.status_code == 201, r.text
    assert r.json()["duplicate"] is False
    ev = db.query(models.VisionEvent).one()
    assert (ev.type, ev.severity, ev.zone_name) == ("intrusion", "urgent", "Stores")
    assert ev.details_json == {"track_id": 4, "armed_by_schedule": True}
    assert ev.snapshot == JPEG
    cam = db.query(models.VisionCamera).one()          # created on the fly
    assert cam.camera_key == "gate" and cam.last_snapshot_event_id == ev.id


def test_event_without_snapshot(client, make_user, make_agent, db):
    _, key = make_agent(make_user())
    assert post_event(client, key).status_code == 201
    assert db.query(models.VisionEvent).one().snapshot is None


def test_duplicate_event_id_is_idempotent(client, make_user, make_agent, db):
    _, key = make_agent(make_user())
    body = event_body()
    first = post_event(client, key, body, JPEG)
    second = post_event(client, key, body, JPEG)
    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json() == {"id": first.json()["id"], "duplicate": True}
    assert db.query(models.VisionEvent).count() == 1


def test_snapshot_limits(client, make_user, make_agent):
    _, key = make_agent(make_user())
    assert post_event(client, key, snapshot=b"\xff\xd8" + b"x" * 300_000).status_code == 413
    assert post_event(client, key, snapshot=PNG).status_code == 415


def test_snapshot_cap(client, make_user, make_agent, db, monkeypatch):
    monkeypatch.setattr(vision_crud, "SNAPSHOT_CAP", 3)
    _, key = make_agent(make_user())
    ids = [post_event(client, key, snapshot=JPEG).json()["id"] for _ in range(5)]
    kept = {e.id for e in db.query(models.VisionEvent).filter(models.VisionEvent.snapshot.isnot(None))}
    assert kept == set(ids[-3:])
    assert db.query(models.VisionEvent).count() == 5


@pytest.mark.parametrize("override", [
    {"type": "fire"}, {"severity": "panic"}, {"event_id": "not-a-uuid"},
    {"camera_key": "Gate Cam"}, {"started_at": "yesterday"},
])
def test_invalid_event_422(client, make_user, make_agent, override):
    _, key = make_agent(make_user())
    assert post_event(client, key, event_body(**override)).status_code == 422


def test_malformed_event_json_422(client, make_user, make_agent):
    _, key = make_agent(make_user())
    r = client.post("/api/agent/events", files={"event": (None, "{not json")},
                    headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 422


# ── review fixes ──────────────────────────────────────────────────────────────

def test_revoked_agent_does_not_lock_out_others(client, make_user, make_agent):
    """A forgotten revoked agent keeps calling; that is not guessing and must not trip
    the per-IP limit for the other agents at the same site."""
    headers = make_user()
    old_id, old_key = make_agent(headers, name="old laptop")
    _, new_key = make_agent(headers, name="new laptop")
    client.delete(f"/api/vision/agents/{old_id}", headers=headers)
    for _ in range(35):
        assert client.post("/api/agent/heartbeat", json=heartbeat(),
                           headers={"Authorization": f"Bearer {old_key}"}).status_code == 401
    assert client.post("/api/agent/heartbeat", json=heartbeat(),
                       headers={"Authorization": f"Bearer {new_key}"}).status_code == 200


def test_oversized_upload_rejected_before_auth(client):
    """Nobody can make the server spool a huge body by posting without a key."""
    big = b"\xff\xd8" + b"x" * 1_000_000
    r = client.post("/api/agent/events", files={"event": (None, "{}"), "snapshot": ("s.jpg", big, "image/jpeg")})
    assert r.status_code == 413
