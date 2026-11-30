import json
from datetime import timedelta
from pathlib import Path

import httpx

from agent.config import AgentConfig, CameraConfig, ModelConfig
from agent.outbox import Outbox
from agent.tests.helpers import T0
from agent.types import new_event
from agent.uploader import Uploader

CFG = AgentConfig(backend_url="https://rsd.test", agent_key="rsda_secret", timezone="UTC",
                  facility_name="Warehouse 7", model=ModelConfig(path=Path("m.onnx")),
                  cameras=[CameraConfig(key="gate", name="Gate", source=0)])


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


class FakeWorker:
    def report(self):
        return {"key": "gate", "name": "Gate", "status": "healthy",
                "health": {"status": "healthy", "fps": 5.0, "blocked_exits": []},
                "zones": [], "counts": {}, "occupancy": {}}


def make(tmp_path, handler, clock=None):
    box = Outbox(tmp_path / "o.db")
    client = httpx.Client(transport=httpx.MockTransport(handler))
    up = Uploader(CFG, box, client, lambda: [FakeWorker()], clock=clock or Clock())
    return box, up


def ev(seconds, snapshot=None):
    e = new_event("gate", "intrusion", "urgent", "Stores", T0 + timedelta(seconds=seconds),
                  {"track_id": 7, "armed_by_schedule": True})
    e.snapshot_jpeg = snapshot
    return e


def test_upload_sends_multipart_with_snapshot(tmp_path):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(201, json={"id": 1, "duplicate": False})

    box, up = make(tmp_path, handler)
    event = ev(1, b"\xff\xd8JPEGDATA")
    box.put_event(event)
    assert up.run_once() == 1
    (req,) = seen
    assert req.url == "https://rsd.test/api/agent/events"
    assert req.headers["authorization"] == "Bearer rsda_secret"
    assert req.headers["content-type"].startswith("multipart/form-data")
    body = req.read()
    assert b"\xff\xd8JPEGDATA" in body and b'filename="snapshot.jpg"' in body
    start = body.index(b'{"event_id"')
    payload = json.loads(body[start:body.index(b"}\r\n", start) + 2])
    assert payload == {"event_id": event.event_id, "camera_key": "gate", "type": "intrusion",
                       "severity": "urgent", "zone_name": "Stores",
                       "started_at": "2026-11-30T12:00:01+00:00",
                       "details": {"track_id": 7, "armed_by_schedule": True}}
    assert box.pending_count() == 0


def test_backend_down_then_back(tmp_path):
    calls, received = [0], []

    def handler(request):
        calls[0] += 1
        if calls[0] <= 3:
            raise httpx.ConnectError("render is asleep")
        body = request.read()
        start = body.index(b'{"event_id"')
        received.append(json.loads(body[start:body.index(b"}\r\n", start) + 2])["started_at"])
        return httpx.Response(201, json={"id": calls[0], "duplicate": False})

    clock = Clock()
    box, up = make(tmp_path, handler, clock)
    for s in (5, 1, 4, 2, 3):
        box.put_event(ev(s))

    pauses = []
    for _ in range(3):
        assert up.run_once() == 0
        pauses.append((up.paused_until - clock.t).total_seconds())
        assert up.run_once() == 0                 # still paused: no extra call
        clock.t = up.paused_until
    assert pauses == [2, 4, 8]
    assert box.pending_count() == 5

    assert up.run_once() == 5
    assert received == [f"2026-11-30T12:00:0{s}+00:00" for s in range(1, 6)]
    assert box.pending_count() == 0


def test_4xx_drops_item_5xx_retries(tmp_path):
    responses = [httpx.Response(422, json={"detail": "bad"}), httpx.Response(503)]

    def handler(request):
        return responses.pop(0)

    box, up = make(tmp_path, handler)
    box.put_event(ev(1))
    box.put_event(ev(2))
    assert up.run_once() == 0
    assert box.pending_count() == 1        # 422 dropped, 503 kept
    assert up.paused_until is not None


def test_429_honours_retry_after(tmp_path):
    clock = Clock()
    box, up = make(tmp_path, lambda r: httpx.Response(429, headers={"Retry-After": "40"}), clock)
    box.put_event(ev(1))
    up.run_once()
    assert (up.paused_until - clock.t).total_seconds() == 40


def test_heartbeat_payload_shape(tmp_path):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    _, up = make(tmp_path, handler)
    assert up.send_heartbeat() is True
    (req,) = seen
    assert req.url == "https://rsd.test/api/agent/heartbeat"
    assert req.headers["authorization"] == "Bearer rsda_secret"
    body = json.loads(req.read())
    assert set(body) == {"agent_version", "facility_name", "sent_at", "cameras"}
    assert body["facility_name"] == "Warehouse 7"
    assert body["cameras"][0]["key"] == "gate"


def test_heartbeat_failure_returns_false(tmp_path):
    def handler(request):
        raise httpx.ConnectError("down")

    _, up = make(tmp_path, handler)
    assert up.send_heartbeat() is False


def test_401_keeps_queue_and_pauses(tmp_path):
    """A rejected key is agent-wide: keep every event and wait, don't drop them."""
    clock = Clock()
    box, up = make(tmp_path, lambda r: httpx.Response(401, json={"detail": "Invalid or revoked agent key."}), clock)
    for s in (1, 2, 3):
        box.put_event(ev(s))
    assert up.run_once() == 0
    assert box.pending_count() == 3
    assert (up.paused_until - clock.t).total_seconds() >= 60
    assert up.run_once() == 0                       # paused: no more calls


def test_heartbeat_401_pauses_too(tmp_path):
    clock = Clock()
    _, up = make(tmp_path, lambda r: httpx.Response(401), clock)
    assert up.send_heartbeat() is False
    assert (up.paused_until - clock.t).total_seconds() >= 60
