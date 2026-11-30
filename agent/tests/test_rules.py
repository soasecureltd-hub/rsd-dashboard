from datetime import timedelta
from zoneinfo import ZoneInfo

from agent.rules import RuleEngine
from agent.tests.helpers import FRAME, T0, person_at, timeline, zone

UTC = ZoneInfo("UTC")
LAGOS = ZoneInfo("Africa/Lagos")
INSIDE = (0.4, 0.4)


def engine(*zones, tz=UTC, cooldown=300):
    return RuleEngine("cam", list(zones), tz, cooldown, FRAME)


def run(eng, frames):
    """frames: list of (now, [tracks]); returns all events."""
    out = []
    for now, tracks in frames:
        out += eng.update(tracks, now)
    return out


def stay(track_id, pos, t0, seconds, step=0.2):
    return [(t, [person_at(track_id, *pos)]) for t in timeline(t0, seconds, step)]


def test_intrusion_needs_one_second_inside():
    assert run(engine(zone()), stay(1, INSIDE, T0, 0.8)) == []
    events = run(engine(zone()), stay(1, INSIDE, T0, 1.2))
    assert [(e.type, e.severity, e.zone_name) for e in events] == [("intrusion", "urgent", "z")]
    assert events[0].details["track_id"] == 1
    assert events[0].details["armed_by_schedule"] is False


def test_intrusion_respects_open_hours_in_site_timezone():
    z = zone(active_hours=("22:00", "06:00"))
    at_2130_lagos = T0.replace(hour=20, minute=30)   # UTC 20:30 = Lagos 21:30
    at_2330_lagos = T0.replace(hour=22, minute=30)
    assert run(engine(z, tz=LAGOS), stay(1, INSIDE, at_2130_lagos, 3)) == []
    events = run(engine(z, tz=LAGOS), stay(1, INSIDE, at_2330_lagos, 3))
    assert len(events) == 1 and events[0].details["armed_by_schedule"] is True


def test_cooldown_suppresses_second_intruder():
    eng = engine(zone())
    first = run(eng, stay(1, INSIDE, T0, 2))
    second = run(eng, stay(2, INSIDE, T0 + timedelta(seconds=60), 2))
    third = run(eng, stay(3, INSIDE, T0 + timedelta(seconds=301), 2))
    assert (len(first), len(second), len(third)) == (1, 0, 1)


def test_loiter_fires_once_at_threshold():
    z = zone(type="loiter")
    assert run(engine(z), stay(1, INSIDE, T0, 59.8)) == []
    events = run(engine(z), stay(1, INSIDE, T0, 200))
    assert [(e.type, e.severity) for e in events] == [("loitering", "attention")]
    assert events[0].details["dwell_seconds"] >= 60


def test_short_occlusion_keeps_dwell():
    z = zone(type="loiter")
    frames = stay(1, INSIDE, T0, 30) + stay(1, INSIDE, T0 + timedelta(seconds=31.5), 30)
    assert len(run(engine(z), frames)) == 1          # 1.5 s gap: still one dwell
    frames = stay(1, INSIDE, T0, 30) + stay(1, INSIDE, T0 + timedelta(seconds=33), 30)
    assert run(engine(z), frames) == []               # 3 s gap: dwell restarts


def test_short_occlusion_no_second_intrusion():
    eng = engine(zone(), cooldown=0)
    frames = stay(1, INSIDE, T0, 3) + stay(1, INSIDE, T0 + timedelta(seconds=4.5), 3)
    assert len(run(eng, frames)) == 1


def test_capacity_needs_five_seconds_over_limit():
    z = zone(name="hall", type="capacity", max_people=2)

    def crowd(seconds):
        return [(t, [person_at(i, 0.3 + i * 0.05, 0.4) for i in range(3)])
                for t in timeline(T0, seconds)]

    assert run(engine(z), crowd(4)) == []
    events = run(engine(z), crowd(5.2))
    assert len(events) == 1 and events[0].type == "over_capacity"
    assert events[0].details == {"people": 3, "max_people": 2}


LINE = ((0.5, 0.0), (0.5, 1.0))   # drawn top to bottom


def test_count_line_in_and_out():
    eng = engine(zone(name="door", type="count_line", points=LINE))
    for i, x in enumerate([0.3, 0.4, 0.45, 0.55, 0.6, 0.7]):
        assert eng.update([person_at(1, x, 0.5), person_at(2, 1 - x, 0.5)],
                          T0 + timedelta(seconds=i * 0.2)) == []
    assert eng.counts == {"door": {"in": 1, "out": 1}}


def test_count_line_touch_and_back_counts_nothing():
    eng = engine(zone(name="door", type="count_line", points=LINE))
    for i, x in enumerate([0.3, 0.45, 0.5, 0.45, 0.3]):
        eng.update([person_at(1, x, 0.5)], T0 + timedelta(seconds=i * 0.2))
    assert eng.counts == {"door": {"in": 0, "out": 0}}


def test_occupancy_reports_people_per_zone():
    far = ((0.7, 0.7), (0.95, 0.7), (0.95, 0.95), (0.7, 0.95))
    eng = engine(zone(name="a"), zone(name="b", type="loiter", points=far))
    eng.update([person_at(1, *INSIDE), person_at(2, 0.45, 0.45), person_at(3, 0.8, 0.8)], T0)
    assert eng.occupancy == {"a": 2, "b": 1}


# ── review fixes ──────────────────────────────────────────────────────────────

def test_simulated_hour_arms_night_zone_in_daytime():
    """Demo mode: a 22:00-06:00 zone must fire during a daytime meeting."""
    z = zone(active_hours=("22:00", "06:00"))
    eng = RuleEngine("cam", [z], UTC, 300, FRAME, simulate_hour=23)
    events = run(eng, stay(1, INSIDE, T0, 2))          # T0 is 12:00 UTC
    assert len(events) == 1 and events[0].details["armed_by_schedule"] is True
    assert events[0].started_at.hour == 12             # real timestamps, only the schedule is simulated


def test_loiter_survives_one_frame_outside():
    z = zone(type="loiter")
    frames = stay(1, INSIDE, T0, 30)
    frames.append((T0 + timedelta(seconds=30.2), [person_at(1, 0.9, 0.9)]))   # one jittery frame outside
    frames += stay(1, INSIDE, T0 + timedelta(seconds=30.4), 31)
    assert len(run(engine(z), frames)) == 1


def test_loiter_resets_after_leaving_for_three_seconds():
    z = zone(type="loiter")
    frames = stay(1, INSIDE, T0, 30) + stay(1, (0.9, 0.9), T0 + timedelta(seconds=30.2), 3)
    frames += stay(1, INSIDE, T0 + timedelta(seconds=33.4), 40)
    assert run(engine(z), frames) == []


def test_active_hours_apply_to_loiter_and_capacity():
    night = ("22:00", "06:00")
    loiter = zone(name="door", type="loiter", active_hours=night)
    assert run(engine(loiter), stay(1, INSIDE, T0, 90)) == []          # noon: disarmed
    hall = zone(name="hall", type="capacity", max_people=0, active_hours=night)
    assert run(engine(hall), stay(1, INSIDE, T0, 10)) == []
    at_night = T0.replace(hour=23)
    assert len(run(engine(hall), stay(1, INSIDE, at_night, 10))) == 1
