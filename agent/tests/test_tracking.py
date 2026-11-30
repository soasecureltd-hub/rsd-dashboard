from agent.tracking import PersonTracker
from agent.types import Detection


def box_at(x, y=100):
    return Detection((x, y, x + 60, y + 160), 0.9)


def test_tracker_keeps_id_across_frames():
    tracker = PersonTracker(frame_rate=5)
    ids = set()
    for i in range(20):
        tracks = tracker.update([box_at(100 + 5 * i)])
        ids |= {t.track_id for t in tracks}
    assert len(ids) == 1


def test_tracker_new_id_for_new_person():
    tracker = PersonTracker(frame_rate=5)
    for i in range(5):
        first = tracker.update([box_at(100 + 5 * i)])
    both = tracker.update([box_at(125), box_at(500)])
    assert len({t.track_id for t in both}) == 2
    assert first[0].track_id in {t.track_id for t in both}


def test_tracker_handles_no_detections():
    tracker = PersonTracker(frame_rate=5)
    assert tracker.update([]) == []
