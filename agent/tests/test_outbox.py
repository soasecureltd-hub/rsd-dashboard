from datetime import timedelta

from agent.outbox import Outbox
from agent.tests.helpers import T0
from agent.types import new_event


def ev(seconds, snapshot=None):
    e = new_event("gate", "intrusion", "urgent", "Stores", T0 + timedelta(seconds=seconds), {"track_id": 1})
    e.snapshot_jpeg = snapshot
    return e


def test_outbox_survives_restart(tmp_path):
    box = Outbox(tmp_path / "outbox.db")
    sent = [ev(3), ev(1, b"\xff\xd8jpeg"), ev(2)]
    for e in sent:
        box.put_event(e)
    box.close()

    box = Outbox(tmp_path / "outbox.db")
    items = box.due(T0)
    assert [i.event.started_at for i in items] == sorted(e.started_at for e in sent)
    assert items[0].event.snapshot_jpeg == b"\xff\xd8jpeg"
    assert items[0].event.details == {"track_id": 1}
    assert items[0].event.event_id == sent[1].event_id
    assert box.pending_count() == 3


def test_mark_sent_and_drop(tmp_path):
    box = Outbox(tmp_path / "o.db")
    box.put_event(ev(1))
    box.put_event(ev(2))
    first, second = box.due(T0)
    box.mark_sent(first.id)
    box.drop(second.id, "rejected")
    assert box.pending_count() == 0


def test_retry_hides_item_until_due(tmp_path):
    box = Outbox(tmp_path / "o.db")
    box.put_event(ev(1))
    (item,) = box.due(T0)
    box.mark_retry(item.id, 1, T0 + timedelta(seconds=10))
    assert box.due(T0 + timedelta(seconds=5)) == []
    (again,) = box.due(T0 + timedelta(seconds=10))
    assert again.attempts == 1
