"""The demo kit: demo.yaml loads without the clips and covers all six capabilities."""
from datetime import datetime, timezone

from agent.cli import DEMO_CONFIG
from agent.config import load_config
from agent.demo.acceptance import check, outcome_tokens

CAPABILITIES = {
    "intrusion": "restricted-zone intrusion",
    "loitering": "loitering",
    "exit_blocked": "blocked emergency exit",
    "camera_covered": "camera tampering / fault",
    "people_in": "people counting",
    "over_capacity": "over-capacity",
}


def test_demo_yaml_is_valid_and_has_expectations():
    cfg = load_config(DEMO_CONFIG)
    assert len(cfg.cameras) == 6
    assert all(cam.expect for cam in cfg.cameras)
    expected = set().union(*(cam.expect for cam in cfg.cameras))
    assert set(CAPABILITIES) <= expected
    assert cfg.model.path.name == "yolox_tiny.onnx"


def test_outcome_tokens_include_counts():
    events = [type("E", (), {"type": "intrusion"})()]
    assert outcome_tokens(events, {"door": {"in": 2, "out": 0}}) == {"intrusion", "people_in"}
    assert outcome_tokens([], {"door": {"in": 0, "out": 1}}) == {"people_out"}


def test_check_reports_missing_and_extra():
    ok, msg = check(["intrusion"], {"intrusion"})
    assert ok and msg == "ok"
    ok, msg = check(["intrusion"], {"intrusion", "loitering"})
    assert not ok and "unexpected: loitering" in msg
    ok, msg = check(["exit_blocked", "condition_cleared"], {"exit_blocked"})
    assert not ok and "missing: condition_cleared" in msg


def test_demo_simulates_night_for_night_only_zones():
    """--demo runs in daytime meetings; night-only zones must still be armed."""
    cfg = load_config(DEMO_CONFIG)
    assert cfg.simulate_hour == 23


def test_acceptance_uses_the_same_schedule_as_demo():
    """No private clock: acceptance must arm zones exactly like --demo does."""
    import agent.demo.acceptance as acc
    assert not hasattr(acc, "CLIP_START_HOUR")
