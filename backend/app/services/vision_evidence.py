"""What the cameras say about a facility, in the assessor's terms.

Plain rules over the last ``days`` of camera events and health:
  * findings  - things to look at (blocked exit, camera faults);
  * suggestions - answers the assessor may want to change, each with its
    reason. Nothing here changes a stored assessment.
"""
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

from app.services.findings_service import FIELD_COPY

STEP_WORSE = {"Excellent": "Good", "Good": "Fair", "Fair": "Poor"}
MIN_OBSERVED_SECONDS = 600
CCTV_GAP = 10                  # points of difference before suggesting a change
RESTRICTED_MIN = 3
EXIT_BLOCKED_FINDING = 600     # seconds in total
TAMPER_URGENT = 1800           # seconds in total
TAMPER_TYPES = ("camera_covered", "camera_blurred", "camera_moved", "camera_offline")

COPY = {
    "exit": {
        "headline": "A fire exit was found blocked",
        "why": "Cameras saw an emergency exit obstructed for {minutes} minutes in total over the "
               "last {days} days, and a blocked exit can trap people during an evacuation.",
        "action": "Clear the exit, find out what was left there, and add exit checks to every shift's rounds.",
    },
    "tamper": {
        "headline": "Camera faults or tampering",
        "why": "Cameras were covered, blurred, moved or offline for {minutes} minutes in total over "
               "the last {days} days, and nothing in their view was watched during that time.",
        "action": "Check the affected cameras, fix or re-aim them, and find out whether anyone interfered with them.",
    },
}


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _total_seconds(events: list, kinds: Iterable[str], now: datetime, last_contact: dict) -> float:
    """Sum of episode lengths: closed ones from their condition_cleared event,
    open ones (no later clearance on the same camera and zone) counted up to the
    camera's last heartbeat (an agent stopped mid-episode can't report the end)."""
    kinds = set(kinds)
    cleared = [e for e in events if e.type == "condition_cleared"
               and (e.details_json or {}).get("cleared_type") in kinds]
    total = sum(float((e.details_json or {}).get("lasted_seconds") or 0) for e in cleared)
    for e in events:
        if e.type not in kinds:
            continue
        start = _aware(e.started_at)
        closed = any(c.camera_id == e.camera_id and c.zone_name == e.zone_name
                     and c.details_json.get("cleared_type") == e.type and _aware(c.started_at) >= start
                     for c in cleared)
        if not closed:
            end = min(now, last_contact.get(e.camera_id, now))
            total += max(0.0, (end - start).total_seconds())
    return total


def _healthy_share(cameras: list, since_day: str) -> tuple[Optional[float], float]:
    observed = healthy = 0.0
    for cam in cameras:
        for day, bucket in ((cam.health_json or {}).get("daily") or {}).items():
            if day >= since_day:
                observed += bucket.get("observed", 0)
                healthy += bucket.get("healthy", 0)
    share = round(healthy / observed * 100, 1) if observed >= MIN_OBSERVED_SECONDS else None
    return share, observed


def _finding(kind: str, severity: str, seconds: float, days: int) -> dict:
    c = COPY[kind]
    return {"severity": severity, "headline": c["headline"],
            "why": c["why"].format(minutes=round(seconds / 60), days=days), "action": c["action"]}


def _suggest(input_data: dict, section: str, field: str, suggested, reason: str) -> dict:
    return {"section": section, "field": field, "label": FIELD_COPY[field][0],
            "current": (input_data.get(section) or {}).get(field), "suggested": suggested, "reason": reason}


def build_evidence(input_data: dict, cameras: list, events: list, now: datetime, days: int = 7) -> dict:
    start = now - timedelta(days=days)
    events = [e for e in events if _aware(e.started_at) >= start]
    counts: dict = {}
    for e in events:
        if e.type != "condition_cleared":
            counts[e.type] = counts.get(e.type, 0) + 1

    share, observed = _healthy_share(cameras, (now - timedelta(days=days - 1)).date().isoformat())
    last_contact = {}
    for cam in cameras:
        seen = (cam.health_json or {}).get("last_heartbeat_at")
        if seen:
            last_contact[cam.id] = _aware(datetime.fromisoformat(seen))
    suggestions, findings = [], []

    cctv = (input_data.get("physical_security") or {}).get("cctv_functionality")
    if share is not None and cctv is not None and abs(float(cctv) - round(share)) >= CCTV_GAP:
        suggestions.append(_suggest(input_data, "physical_security", "cctv_functionality", round(share),
                                    f"Cameras were working {round(share)}% of the time over the last {days} days."))

    intrusions = [e for e in events if e.type == "intrusion"]
    after_hours = sum(1 for e in intrusions if (e.details_json or {}).get("armed_by_schedule"))
    current = (input_data.get("access_control") or {}).get("after_hours_security")
    if after_hours >= 1 and current in STEP_WORSE:
        word = "intrusion" if after_hours == 1 else "intrusions"
        suggestions.append(_suggest(input_data, "access_control", "after_hours_security", STEP_WORSE[current],
                                    f"{after_hours} after-hours {word} detected by cameras."))
    current = (input_data.get("access_control") or {}).get("restricted_area_protection")
    if len(intrusions) >= RESTRICTED_MIN and current in STEP_WORSE:
        suggestions.append(_suggest(input_data, "access_control", "restricted_area_protection",
                                    STEP_WORSE[current], f"{len(intrusions)} people seen in restricted areas."))

    blocked = _total_seconds(events, ["exit_blocked"], now, last_contact)
    if blocked >= EXIT_BLOCKED_FINDING:
        findings.append(_finding("exit", "attention", blocked, days))
    if any(e.type in TAMPER_TYPES for e in events):
        faulty = _total_seconds(events, TAMPER_TYPES, now, last_contact)
        findings.append(_finding("tamper", "urgent" if faulty >= TAMPER_URGENT else "attention", faulty, days))
    findings.sort(key=lambda f: f["severity"] != "urgent")

    return {
        "has_cameras": bool(cameras), "days": days, "cameras_total": len(cameras),
        "healthy_share": share, "observed_hours": round(observed / 3600, 1),
        "counts": counts, "findings": findings, "suggestions": suggestions,
    }
