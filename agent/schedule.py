"""Open-hours checks in the site's own timezone."""
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def is_armed(active_hours: Optional[tuple[str, str]], now: datetime, tz: ZoneInfo) -> bool:
    """Whether a rule with these hours is active at ``now`` (an aware datetime).

    None = always armed. Start is inclusive, end exclusive; a start later than
    the end wraps midnight (22:00-06:00).
    """
    if active_hours is None:
        return True
    local = now.astimezone(tz)
    t = local.hour * 60 + local.minute
    start, end = (_minutes(h) for h in active_hours)
    if start == end:
        return True
    if start < end:
        return start <= t < end
    return t >= start or t < end
