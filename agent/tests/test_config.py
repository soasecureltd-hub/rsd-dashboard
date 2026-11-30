import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from agent.config import load_config

BASE = """
backend_url: https://example.test
agent_key: rsda_test
timezone: Africa/Lagos
model:
  path: models/m.onnx
cameras:
  - key: gate
    name: Gate
    source: 0
"""


def write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "agent.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def test_loads_minimal_config(tmp_path):
    cfg = load_config(write(tmp_path, BASE))
    assert cfg.cameras[0].source == 0
    assert cfg.tz.key == "Africa/Lagos"
    assert cfg.process_fps == 5 and cfg.process_width == 640 and cfg.cooldown_seconds == 300


def test_relative_paths_resolve_against_yaml_dir(tmp_path):
    cfg = load_config(write(tmp_path, BASE))
    assert cfg.model.path == tmp_path / "models/m.onnx"


def test_zone_file_is_merged(tmp_path):
    (tmp_path / "zones").mkdir()
    (tmp_path / "zones" / "gate.json").write_text(json.dumps({
        "reference_image": "gate.png",
        "zones": [{"name": "Stores", "type": "restricted",
                   "points": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5]]}],
    }))
    cfg = load_config(write(tmp_path, BASE))
    cam = cfg.cameras[0]
    assert [z.name for z in cam.zones] == ["Stores"]
    assert cam.reference_image == tmp_path / "zones" / "gate.png"


def test_agent_key_from_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("RSD_AGENT_KEY", "rsda_from_env")
    cfg = load_config(write(tmp_path, BASE.replace("agent_key: rsda_test", "agent_key: ''")))
    assert cfg.agent_key == "rsda_from_env"


TRI = "[[0.1, 0.1], [0.5, 0.1], [0.5, 0.5]]"


def with_zone(zone_yaml: str, camera_extra: str = "") -> str:
    return BASE + camera_extra + "    zones:\n" + zone_yaml


@pytest.mark.parametrize("text", [
    with_zone("      - {name: z, type: restricted, points: [[0.1, 0.1], [1.5, 0.1], [0.5, 0.5]]}\n"),
    with_zone("      - {name: z, type: count_line, points: " + TRI + "}\n"),
    with_zone("      - {name: z, type: loiter, points: [[0.1, 0.1], [0.5, 0.5]]}\n"),
    with_zone("      - {name: z, type: capacity, points: " + TRI + "}\n"),
    with_zone("      - {name: z, type: exit, points: " + TRI + "}\n"),
    BASE.replace("Africa/Lagos", "Mars/Base"),
    with_zone("      - {name: z, type: restricted, points: " + TRI + ", active_hours: ['25:00', '06:00']}\n"),
    BASE + "  - key: gate\n    name: Gate 2\n    source: 1\n",
    BASE.replace("key: gate", "key: Gate Cam"),
], ids=["point-out-of-range", "count-line-3-points", "polygon-2-points", "capacity-no-max",
        "exit-no-reference", "bad-timezone", "bad-hours", "duplicate-keys", "bad-key"])
def test_invalid_values_rejected(tmp_path, text):
    with pytest.raises(ValidationError):
        load_config(write(tmp_path, text))


def test_defaults_applied(tmp_path):
    cfg = load_config(write(tmp_path, with_zone(
        "      - {name: a, type: loiter, points: " + TRI + "}\n"
        "      - {name: b, type: exit, points: " + TRI + "}\n"
        "      - {name: c, type: restricted, points: " + TRI + "}\n",
        camera_extra="    reference_image: ref.png\n")))
    th = {z.name: z.threshold_seconds for z in cfg.cameras[0].zones}
    assert th == {"a": 60, "b": 30, "c": None}
