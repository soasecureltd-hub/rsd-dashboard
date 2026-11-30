"""Shared builders for agent tests."""
from datetime import datetime, timedelta, timezone

from agent.config import ZoneConfig
from agent.types import Track

FRAME = (1000, 1000)
T0 = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
SQUARE = ((0.2, 0.2), (0.6, 0.2), (0.6, 0.6), (0.2, 0.6))


def zone(name="z", type="restricted", points=SQUARE, **kw):
    return ZoneConfig(name=name, type=type, points=list(points), **kw)


def person_at(track_id, x, y, w=60, h=160):
    """A track whose feet (bottom-centre) are at normalised (x, y) on FRAME."""
    px, py = x * FRAME[0], y * FRAME[1]
    return Track(track_id=track_id, box=(px - w / 2, py - h, px + w / 2, py), score=0.9)


def timeline(t0, seconds, step=0.2):
    n = int(round(seconds / step))
    return [t0 + timedelta(seconds=i * step) for i in range(n + 1)]
