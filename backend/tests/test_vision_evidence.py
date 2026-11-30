"""Camera evidence -> plain-language findings and suggested answer changes."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.services.findings_service import FIELD_COPY
from app.services.vision_evidence import build_evidence
from tests.conftest import assessment_payload
from tests.test_vision_agent_api import event_body, heartbeat, post_event

NOW = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)


def camera(cid=1, daily=None):
    return SimpleNamespace(id=cid, health_json={"daily": daily or {}})


def ev(type, hours_ago=1, camera_id=1, zone=None, **details):
    return SimpleNamespace(type=type, camera_id=camera_id, zone_name=zone, details_json=details,
                           started_at=NOW - timedelta(hours=hours_ago))


def answers(**kw):
    return assessment_payload(**kw)


def by_field(result):
    return {s["field"]: s for s in result["suggestions"]}


def test_no_cameras_means_has_cameras_false_and_nothing_suggested():
    r = build_evidence(answers(), [], [], NOW)
    assert r["has_cameras"] is False and r["suggestions"] == [] and r["findings"] == []
    assert r["healthy_share"] is None and r["days"] == 7


def test_cctv_functionality_suggested_only_on_10_point_gap():
    cams = [camera(daily={"2026-11-30": {"observed": 3000, "healthy": 2010}})]   # 67 %
    s = by_field(build_evidence(answers(cctv_functionality=85), cams, [], NOW))["cctv_functionality"]
    assert (s["section"], s["current"], s["suggested"]) == ("physical_security", 85, 67)
    assert s["reason"] == "Cameras were working 67% of the time over the last 7 days."
    assert s["label"] == FIELD_COPY["cctv_functionality"][0]   # same wording as Key findings
    cams = [camera(daily={"2026-11-30": {"observed": 3000, "healthy": 2400}})]   # 80 %
    assert "cctv_functionality" not in by_field(build_evidence(answers(cctv_functionality=85), cams, [], NOW))


def test_healthy_share_across_cameras_and_days_in_window():
    cams = [camera(1, {"2026-11-29": {"observed": 1000, "healthy": 1000},
                       "2026-11-10": {"observed": 9000, "healthy": 0}}),        # outside window
            camera(2, {"2026-11-30": {"observed": 1000, "healthy": 0}})]
    r = build_evidence(answers(), cams, [], NOW)
    assert r["healthy_share"] == 50.0 and r["cameras_total"] == 2
    assert r["observed_hours"] == pytest.approx(0.6, abs=0.05)


def test_too_little_observation_no_share():
    cams = [camera(daily={"2026-11-30": {"observed": 599, "healthy": 0}})]
    r = build_evidence(answers(), cams, [], NOW)
    assert r["healthy_share"] is None and "cctv_functionality" not in by_field(r)


def test_after_hours_intrusion_steps_answer_down():
    events = [ev("intrusion", armed_by_schedule=True), ev("intrusion", armed_by_schedule=False)]
    s = by_field(build_evidence(answers(quality="Good"), [camera()], events, NOW))["after_hours_security"]
    assert (s["section"], s["current"], s["suggested"]) == ("access_control", "Good", "Fair")
    assert s["reason"] == "1 after-hours intrusion detected by cameras."
    assert "after_hours_security" not in by_field(build_evidence(answers(quality="Poor"), [camera()], events, NOW))


def test_restricted_needs_three():
    two = [ev("intrusion", armed_by_schedule=False)] * 2
    assert "restricted_area_protection" not in by_field(build_evidence(answers(), [camera()], two, NOW))
    three = two + [ev("intrusion", armed_by_schedule=False)]
    s = by_field(build_evidence(answers(quality="Excellent"), [camera()], three, NOW))["restricted_area_protection"]
    assert (s["current"], s["suggested"]) == ("Excellent", "Good")
    assert s["reason"] == "3 people seen in restricted areas."


def test_exit_blocked_total_includes_open_episode():
    closed = [ev("exit_blocked", hours_ago=5, zone="Exit B"),
              ev("condition_cleared", hours_ago=4.95, zone="Exit B", cleared_type="exit_blocked", lasted_seconds=300)]
    r = build_evidence(answers(), [camera()], closed, NOW)
    assert r["findings"] == []                                  # 5 minutes: under 10
    still_blocked = closed + [ev("exit_blocked", hours_ago=0.1, zone="Exit B")]   # 6 min and counting
    (finding,) = build_evidence(answers(), [camera()], still_blocked, NOW)["findings"]
    assert finding["severity"] == "attention"
    assert finding["headline"] == "A fire exit was found blocked"
    assert "11 minutes" in finding["why"]


def test_tamper_urgent_after_30_minutes():
    short = [ev("camera_covered", hours_ago=3),
             ev("condition_cleared", hours_ago=2.9, cleared_type="camera_covered", lasted_seconds=120)]
    (f,) = build_evidence(answers(), [camera()], short, NOW)["findings"]
    assert (f["severity"], f["headline"]) == ("attention", "Camera faults or tampering")
    long = short + [ev("camera_offline", hours_ago=1)]                     # open for an hour
    (f,) = build_evidence(answers(), [camera()], long, NOW)["findings"]
    assert f["severity"] == "urgent"


def test_events_outside_window_ignored():
    old = [ev("intrusion", hours_ago=24 * 8, armed_by_schedule=True)] * 5
    r = build_evidence(answers(), [camera()], old, NOW)
    assert r["suggestions"] == [] and r["counts"] == {}


def test_counts_and_urgent_first():
    events = [ev("camera_offline", hours_ago=1), ev("exit_blocked", hours_ago=1, zone="X"),
              ev("loitering"), ev("loitering")]
    r = build_evidence(answers(), [camera()], events, NOW)
    assert r["counts"] == {"camera_offline": 1, "exit_blocked": 1, "loitering": 2}
    assert [f["severity"] for f in r["findings"]] == ["urgent", "attention"]


def test_copy_has_no_jargon():
    events = [ev("camera_offline", hours_ago=2), ev("exit_blocked", hours_ago=2, zone="X")]
    events += [ev("intrusion", armed_by_schedule=True)] * 3
    cams = [camera(daily={"2026-11-30": {"observed": 3600, "healthy": 1000}})]
    r = build_evidence(answers(), cams, events, NOW)
    text = " ".join([f["headline"] + f["why"] + f["action"] for f in r["findings"]] +
                    [s["reason"] for s in r["suggestions"]]).lower()
    for jargon in ("z-score", "sigma", "σ", "baseline", "anomal", "deviation", "feature"):
        assert jargon not in text


# ── endpoint ──────────────────────────────────────────────────────────────────

def test_endpoint_matches_facility_case_insensitively(client, make_user, make_agent, create_assessment):
    headers = make_user()
    _, key = make_agent(headers, facility_name="warehouse 7 ")
    _, other_key = make_agent(headers, facility_name="Head Office", name="HQ laptop")
    auth = {"Authorization": f"Bearer {key}"}
    client.post("/api/agent/heartbeat", json=heartbeat(), headers=auth)
    for _ in range(3):
        post_event(client, key, event_body(started_at=datetime.now(timezone.utc).isoformat()))
    post_event(client, other_key, event_body(type="loitering", severity="attention",
                                             started_at=datetime.now(timezone.utc).isoformat()))
    aid = create_assessment(headers, quality="Good", facility_name="Warehouse 7")["id"]
    r = client.get(f"/api/vision/evidence/{aid}", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["has_cameras"] is True and body["cameras_total"] == 1
    assert body["counts"] == {"intrusion": 3}
    assert {s["field"] for s in body["suggestions"]} >= {"after_hours_security", "restricted_area_protection"}

    unrelated = create_assessment(headers, facility_name="Depot")["id"]
    assert client.get(f"/api/vision/evidence/{unrelated}", headers=headers).json()["has_cameras"] is False


def test_endpoint_other_user_404(client, make_user, create_assessment):
    aid = create_assessment(make_user())["id"]
    bob = make_user("bob@example.com")
    assert client.get(f"/api/vision/evidence/{aid}", headers=bob).status_code == 404
    assert client.get(f"/api/vision/evidence/{aid}").status_code == 401


def test_open_episode_ends_at_last_contact():
    """An agent stopped mid-episode must not count the camera as faulty until now."""
    last_seen = (NOW - timedelta(hours=3)).isoformat()
    cams = [SimpleNamespace(id=1, health_json={"daily": {}, "last_heartbeat_at": last_seen})]
    events = [ev("camera_covered", hours_ago=3.1)]          # covered 6 min before the agent stopped
    (f,) = build_evidence(answers(), cams, events, NOW)["findings"]
    assert f["severity"] == "attention" and "6 minutes" in f["why"]
