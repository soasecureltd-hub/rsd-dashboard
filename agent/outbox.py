"""Durable local queue: events wait here until the backend has accepted them.

SQLite on disk, so nothing is lost if the network drops or the agent restarts.
"""
import json
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from agent.types import Event

SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_json TEXT NOT NULL,
    snapshot BLOB,
    started_at TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    retry_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS outbox_order ON outbox (started_at, id);
CREATE TABLE IF NOT EXISTS dropped (
    id INTEGER PRIMARY KEY, event_json TEXT NOT NULL, reason TEXT NOT NULL, dropped_at TEXT NOT NULL
);
"""


@dataclass
class OutboxItem:
    id: int
    event: Event
    attempts: int


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def event_to_json(event: Event) -> str:
    return json.dumps({
        "event_id": event.event_id, "camera_key": event.camera_key, "type": event.type,
        "severity": event.severity, "zone_name": event.zone_name,
        "started_at": _iso(event.started_at), "details": event.details,
    })


def event_from_json(text: str, snapshot) -> Event:
    d = json.loads(text)
    return Event(d["event_id"], d["camera_key"], d["type"], d["severity"], d["zone_name"],
                 datetime.fromisoformat(d["started_at"]), d["details"], snapshot)


class Outbox:
    def __init__(self, path: Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.executescript(SCHEMA)

    def put_event(self, event: Event) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO outbox (event_json, snapshot, started_at) VALUES (?, ?, ?)",
                (event_to_json(event), event.snapshot_jpeg, _iso(event.started_at)))

    def due(self, now: datetime, limit: int = 20) -> list[OutboxItem]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, event_json, snapshot, attempts FROM outbox "
                "WHERE retry_at = '' OR retry_at <= ? ORDER BY started_at, id LIMIT ?",
                (_iso(now), limit)).fetchall()
        return [OutboxItem(r[0], event_from_json(r[1], r[2]), r[3]) for r in rows]

    def mark_sent(self, item_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM outbox WHERE id = ?", (item_id,))

    def mark_retry(self, item_id: int, attempts: int, retry_at: datetime) -> None:
        with self._lock:
            self._db.execute("UPDATE outbox SET attempts = ?, retry_at = ? WHERE id = ?",
                             (attempts, _iso(retry_at), item_id))

    def drop(self, item_id: int, reason: str) -> None:
        """Remove an item the backend will never accept; keep a record of it."""
        with self._lock:
            self._db.execute(
                "INSERT INTO dropped (id, event_json, reason, dropped_at) "
                "SELECT id, event_json, ?, ? FROM outbox WHERE id = ?",
                (reason, _iso(datetime.now(timezone.utc)), item_id))
            self._db.execute("DELETE FROM outbox WHERE id = ?", (item_id,))

    def pending_count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]

    def close(self) -> None:
        with self._lock:
            self._db.close()
