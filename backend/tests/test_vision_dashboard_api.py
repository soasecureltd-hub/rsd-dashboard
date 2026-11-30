"""Dashboard side of Live monitoring: agents, cameras, events, snapshots."""
from datetime import timedelta

import pytest

from app import models, vision_crud
from tests.test_vision_agent_api import JPEG, event_body, heartbeat, post_event


def agent_headers(key):
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture
def site(client, make_user, make_agent):
    """A user with one agent that has sent a heartbeat."""
    headers = make_user()
    agent_id, key = make_agent(headers, facility_name="Warehouse 7")
    assert client.post("/api/agent/heartbeat", json=heartbeat(), headers=agent_headers(key)).status_code == 200
    return headers, agent_id, key


def test_list_agents_online_flag(client, site, db):
    headers, agent_id, _ = site
    (agent,) = client.get("/api/vision/agents", headers=headers).json()
    assert agent["id"] == agent_id and agent["online"] is True and agent["camera_count"] == 1
    assert "key" not in agent and agent["facility_name"] == "Warehouse 7"

    row = db.get(models.VisionAgent, agent_id)
    row.last_seen_at = vision_crud.utc_now() - timedelta(seconds=91)
    db.commit()
    assert client.get("/api/vision/agents", headers=headers).json()[0]["online"] is False


def test_revoke_blocks_agent_but_keeps_events(client, site):
    headers, agent_id, key = site
    post_event(client, key)
    assert client.delete(f"/api/vision/agents/{agent_id}", headers=headers).status_code == 204
    assert post_event(client, key).status_code == 401
    assert len(client.get("/api/vision/events", headers=headers).json()) == 1
    (agent,) = client.get("/api/vision/agents", headers=headers).json()
    assert agent["revoked"] is True
    assert client.get("/api/vision/cameras", headers=headers).json() == []


def test_cameras_list(client, site):
    headers, agent_id, key = site
    post_event(client, key, snapshot=JPEG)
    (cam,) = client.get("/api/vision/cameras", headers=headers).json()
    assert cam["camera_key"] == "gate" and cam["name"] == "Gate" and cam["status"] == "healthy"
    assert cam["agent_id"] == agent_id and cam["agent_name"] == "Site laptop"
    assert cam["facility_name"] == "Warehouse 7" and cam["agent_online"] is True
    assert cam["counts"] == {"door": {"in": 3, "out": 1}}
    assert cam["last_snapshot_event_id"] is not None
    assert "daily" not in cam["health"] and "last_heartbeat_at" not in cam["health"]


def test_events_newest_first_and_polling_after_id(client, site):
    headers, _, key = site
    ids = [post_event(client, key).json()["id"] for _ in range(3)]
    events = client.get("/api/vision/events", headers=headers).json()
    assert [e["id"] for e in events] == ids[::-1]
    newer = client.get(f"/api/vision/events?after_id={ids[0]}", headers=headers).json()
    assert [e["id"] for e in newer] == ids[:0:-1]
    older = client.get(f"/api/vision/events?before_id={ids[2]}&limit=1", headers=headers).json()
    assert [e["id"] for e in older] == [ids[1]]
    e = events[0]
    assert e["camera_name"] == "Gate" and e["agent_name"] == "Site laptop"
    assert e["details"] == {"track_id": 4, "armed_by_schedule": True}
    assert e["has_snapshot"] is False and e["acknowledged_at"] is None


def test_events_filter_by_type_and_camera(client, site):
    headers, _, key = site
    post_event(client, key, event_body(type="loitering", severity="attention"))
    post_event(client, key, event_body(camera_key="yard"))
    loiter = client.get("/api/vision/events?type=loitering", headers=headers).json()
    assert [e["type"] for e in loiter] == ["loitering"]
    yard_id = next(c["id"] for c in client.get("/api/vision/cameras", headers=headers).json()
                   if c["camera_key"] == "yard")
    yard = client.get(f"/api/vision/events?camera_id={yard_id}", headers=headers).json()
    assert len(yard) == 1 and yard[0]["camera_id"] == yard_id


def test_snapshot_download(client, site):
    headers, _, key = site
    with_img = post_event(client, key, snapshot=JPEG).json()["id"]
    without = post_event(client, key).json()["id"]
    r = client.get(f"/api/vision/events/{with_img}/snapshot", headers=headers)
    assert r.status_code == 200 and r.content == JPEG
    assert r.headers["content-type"] == "image/jpeg"
    assert r.headers["cache-control"] == "private, max-age=3600"
    assert client.get(f"/api/vision/events/{without}/snapshot", headers=headers).status_code == 404


def test_ack_is_idempotent(client, site):
    headers, _, key = site
    eid = post_event(client, key).json()["id"]
    first = client.post(f"/api/vision/events/{eid}/ack", headers=headers)
    second = client.post(f"/api/vision/events/{eid}/ack", headers=headers)
    assert first.status_code == 200 and first.json()["acknowledged_at"]
    assert second.json()["acknowledged_at"] == first.json()["acknowledged_at"]


def test_other_users_cannot_see_anything(client, site, make_user):
    headers, agent_id, key = site
    eid = post_event(client, key, snapshot=JPEG).json()["id"]
    bob = make_user("bob@example.com")
    assert client.get("/api/vision/agents", headers=bob).json() == []
    assert client.get("/api/vision/cameras", headers=bob).json() == []
    assert client.get("/api/vision/events", headers=bob).json() == []
    assert client.get(f"/api/vision/events/{eid}/snapshot", headers=bob).status_code == 404
    assert client.post(f"/api/vision/events/{eid}/ack", headers=bob).status_code == 404
    assert client.delete(f"/api/vision/agents/{agent_id}", headers=bob).status_code == 404


def test_requires_login(client):
    for path in ("/api/vision/agents", "/api/vision/cameras", "/api/vision/events"):
        assert client.get(path).status_code == 401


@pytest.mark.parametrize("limit", [0, 101])
def test_limit_bounds_422(client, site, limit):
    headers, _, _ = site
    assert client.get(f"/api/vision/events?limit={limit}", headers=headers).status_code == 422


def test_event_list_does_not_load_photos(client, site, db):
    """The feed polls every 5 s; it must not pull every photo out of the database."""
    from sqlalchemy import inspect as sa_inspect
    headers, _, key = site
    post_event(client, key, snapshot=JPEG)
    row = vision_crud.list_events(db, db.query(models.User).one().id)[0]
    assert "snapshot" in sa_inspect(row[0]).unloaded
    assert client.get("/api/vision/events", headers=headers).json()[0]["has_snapshot"] is True
