import pytest

from agent.draw_zones import merge_zone, pixels_to_normalised


def test_pixels_to_normalised():
    assert pixels_to_normalised([(0, 0), (640, 360), (320, 90)], (640, 360)) == \
        [(0.0, 0.0), (1.0, 1.0), (0.5, 0.25)]


def test_pixels_are_clamped_and_rounded():
    assert pixels_to_normalised([(-5, 400), (213, 120)], (640, 360)) == [(0.0, 1.0), (0.3328, 0.3333)]


def test_merge_zone_replaces_same_name():
    existing = {"reference_image": "gate.png",
                "zones": [{"name": "Stores", "type": "restricted", "points": [[0, 0], [1, 0], [1, 1]]},
                          {"name": "Door", "type": "count_line", "points": [[0, 0], [1, 1]]}]}
    new = {"name": "Stores", "type": "loiter", "points": [[0.1, 0.1], [0.2, 0.1], [0.2, 0.2]]}
    merged = merge_zone(existing, new)
    assert [z["name"] for z in merged["zones"]] == ["Stores", "Door"]
    assert merged["zones"][0]["type"] == "loiter"
    assert merged["reference_image"] == "gate.png"
    assert existing["zones"][0]["type"] == "restricted"       # input not mutated


def test_merge_zone_appends_new_name():
    merged = merge_zone({}, {"name": "Exit", "type": "exit", "points": [[0, 0], [1, 0], [1, 1]]})
    assert merged == {"zones": [{"name": "Exit", "type": "exit", "points": [[0, 0], [1, 0], [1, 1]]}]}
