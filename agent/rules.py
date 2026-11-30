"""Zone rules on tracked people: intrusion, loitering, counting, capacity.

Pure logic: time comes only from the ``now`` passed to ``update``.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from agent.config import ZoneConfig
from agent.geometry import anchor, point_in_polygon, segments_cross, side_of_line
from agent.schedule import is_armed
from agent.types import Event, Track, new_event

INTRUSION_AFTER = 1.0      # seconds inside a restricted zone before it counts
CAPACITY_AFTER = 5.0       # seconds over the limit before it counts
FORGET_AFTER = 2.0         # a track missing longer than this is forgotten

POLYGON_TYPES = ("restricted", "loiter", "capacity", "exit")


@dataclass
class _TrackState:
    last_seen: datetime
    entered: dict = field(default_factory=dict)        # zone -> entered_at
    handled: set = field(default_factory=set)          # zones whose intrusion was dealt with
    loitered: set = field(default_factory=set)         # zones this track already loitered in
    line_side: dict = field(default_factory=dict)      # line -> (side sign, anchor)
    outside: dict = field(default_factory=dict)        # zone -> first time seen outside it again


@dataclass
class _ZoneState:
    cooldown_until: Optional[datetime] = None
    over_since: Optional[datetime] = None
    over_reported: bool = False


class RuleEngine:
    def __init__(self, camera_key: str, zones: list[ZoneConfig], tz: ZoneInfo,
                 cooldown_seconds: int, frame_size: tuple[int, int], simulate_hour: Optional[int] = None):
        self.camera_key = camera_key
        self.simulate_hour = simulate_hour     # demo only: open hours behave as if it were this hour
        self.zones = [z for z in zones if z.type != "exit"]   # exits: see exit_check
        self.tz = tz
        self.cooldown = timedelta(seconds=cooldown_seconds)
        self.frame_size = frame_size
        self._tracks: dict[int, _TrackState] = {}
        self._zone_state = {z.name: _ZoneState() for z in self.zones}
        self.counts = {z.name: {"in": 0, "out": 0} for z in self.zones if z.type == "count_line"}
        self.occupancy = {z.name: 0 for z in self.zones if z.type in POLYGON_TYPES}

    def set_frame_size(self, size: tuple[int, int]) -> None:
        self.frame_size = size

    # ── helpers ───────────────────────────────────────────────────────────────
    def _armed(self, zone: ZoneConfig, now: datetime) -> bool:
        when = now
        if self.simulate_hour is not None:
            when = now.astimezone(self.tz).replace(hour=self.simulate_hour, minute=0)
        return is_armed(zone.active_hours, when, self.tz)

    def _cooling(self, zone: ZoneConfig, now: datetime) -> bool:
        until = self._zone_state[zone.name].cooldown_until
        return until is not None and now < until

    def _fire(self, zone: ZoneConfig, now: datetime, out: list, type: str, severity: str,
              started_at: datetime, details: dict) -> None:
        self._zone_state[zone.name].cooldown_until = now + self.cooldown
        out.append(new_event(self.camera_key, type, severity, zone.name, started_at, details))

    # ── main step ─────────────────────────────────────────────────────────────
    def update(self, tracks: list[Track], now: datetime) -> list[Event]:
        events: list[Event] = []
        for tid in [t for t, s in self._tracks.items()
                    if (now - s.last_seen).total_seconds() > FORGET_AFTER]:
            del self._tracks[tid]

        inside_count = {name: 0 for name in self.occupancy}
        for track in tracks:
            state = self._tracks.get(track.track_id)
            if state is None:
                state = self._tracks[track.track_id] = _TrackState(last_seen=now)
            state.last_seen = now
            pt = anchor(track.box, self.frame_size)

            for zone in self.zones:
                if zone.type == "count_line":
                    self._count(zone, state, pt)
                    continue
                if not point_in_polygon(pt, zone.points):
                    # Box jitter or feet hidden for a moment must not restart the dwell:
                    # only staying out longer than FORGET_AFTER ends the visit.
                    if zone.name in state.entered:
                        left = state.outside.setdefault(zone.name, now)
                        if (now - left).total_seconds() > FORGET_AFTER:
                            state.entered.pop(zone.name, None)
                            state.handled.discard(zone.name)
                            state.outside.pop(zone.name, None)
                    continue
                state.outside.pop(zone.name, None)
                inside_count[zone.name] += 1
                entered = state.entered.setdefault(zone.name, now)
                dwell = (now - entered).total_seconds()

                if zone.type == "restricted" and zone.name not in state.handled \
                        and dwell >= INTRUSION_AFTER and self._armed(zone, now):
                    state.handled.add(zone.name)
                    if not self._cooling(zone, now):
                        self._fire(zone, now, events, "intrusion", "urgent", entered, {
                            "track_id": track.track_id,
                            "armed_by_schedule": zone.active_hours is not None,
                        })
                elif zone.type == "loiter" and zone.name not in state.loitered \
                        and dwell >= zone.threshold_seconds and self._armed(zone, now):
                    state.loitered.add(zone.name)
                    if not self._cooling(zone, now):
                        self._fire(zone, now, events, "loitering", "attention", entered, {
                            "track_id": track.track_id, "dwell_seconds": round(dwell, 1),
                        })

        for zone in self.zones:
            if zone.type == "capacity":
                armed = self._armed(zone, now)
                self._capacity(zone, inside_count[zone.name] if armed else 0, now, events)
        self.occupancy = inside_count
        return events

    def _count(self, zone: ZoneConfig, state: _TrackState, pt) -> None:
        a, b = zone.points
        side = side_of_line(pt, a, b)
        if side == 0:
            return                                   # on the line: wait for a side
        sign = 1 if side > 0 else -1
        prev = state.line_side.get(zone.name)
        if prev is not None and prev[0] != sign and segments_cross(prev[1], pt, a, b):
            self.counts[zone.name]["in" if prev[0] > 0 else "out"] += 1
        state.line_side[zone.name] = (sign, pt)

    def _capacity(self, zone: ZoneConfig, people: int, now: datetime, events: list) -> None:
        zs = self._zone_state[zone.name]
        if people <= zone.max_people:
            zs.over_since, zs.over_reported = None, False
            return
        if zs.over_since is None:
            zs.over_since = now
        if not zs.over_reported and (now - zs.over_since).total_seconds() >= CAPACITY_AFTER:
            zs.over_reported = True
            if not self._cooling(zone, now):
                self._fire(zone, now, events, "over_capacity", "attention", zs.over_since,
                           {"people": people, "max_people": zone.max_people})
