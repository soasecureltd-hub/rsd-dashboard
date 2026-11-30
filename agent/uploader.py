"""Sends queued events and regular heartbeats to the RSD backend.

When the backend is unreachable (Render's free plan sleeps) or busy, the whole
queue pauses with exponential backoff, so events still arrive in order.
"""
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

import httpx

from agent import __version__
from agent.config import AgentConfig
from agent.outbox import Outbox, OutboxItem, event_to_json

log = logging.getLogger(__name__)
HEARTBEAT_SECONDS = 30
MAX_BACKOFF = 300
RETRYABLE = {408, 429}
AGENT_WIDE = {401, 403}       # key refused: keep everything, wait
AUTH_PAUSE = 300


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Uploader:
    def __init__(self, cfg: AgentConfig, outbox: Outbox, client: httpx.Client,
                 workers: Callable[[], list], clock: Callable[[], datetime] = utc_now):
        self.cfg, self.outbox, self.client, self.workers, self.clock = cfg, outbox, client, workers, clock
        self.paused_until: Optional[datetime] = None
        self._failures = 0
        self._warned_key = False
        self._headers = {"Authorization": f"Bearer {cfg.agent_key}"}

    @classmethod
    def create(cls, cfg: AgentConfig, outbox: Outbox, workers) -> "Uploader":
        return cls(cfg, outbox, httpx.Client(timeout=15), workers)

    def _url(self, path: str) -> str:
        return f"{self.cfg.backend_url}{path}"

    # ── backoff ───────────────────────────────────────────────────────────────
    def _pause(self, now: datetime, retry_after: Optional[float] = None) -> None:
        self._failures += 1
        delay = retry_after if retry_after is not None else min(2 ** self._failures, MAX_BACKOFF)
        self.paused_until = now + timedelta(seconds=delay)

    def _note_auth_failure(self, status: int) -> None:
        if status == 401 and not self._warned_key:
            self._warned_key = True
            log.error("agent key rejected - check agent_key / RSD_AGENT_KEY")

    # ── events ────────────────────────────────────────────────────────────────
    def _post_event(self, item: OutboxItem) -> httpx.Response:
        # Always multipart (a filename-less part is a plain form field), with or without a photo.
        files = {"event": (None, event_to_json(item.event))}
        if item.event.snapshot_jpeg:
            files["snapshot"] = ("snapshot.jpg", item.event.snapshot_jpeg, "image/jpeg")
        return self.client.post(self._url("/api/agent/events"), headers=self._headers, files=files)

    def run_once(self) -> int:
        now = self.clock()
        if self.paused_until is not None and now < self.paused_until:
            return 0
        sent = 0
        for item in self.outbox.due(now):
            try:
                resp = self._post_event(item)
            except httpx.HTTPError as exc:
                log.warning("upload failed (%s); %d event(s) waiting", exc.__class__.__name__,
                            self.outbox.pending_count())
                self.outbox.mark_retry(item.id, item.attempts + 1, now)
                self._pause(now)
                return sent
            if resp.is_success:
                self.outbox.mark_sent(item.id)
                sent += 1
                self._failures, self.paused_until = 0, None
            elif resp.status_code in RETRYABLE or resp.status_code >= 500:
                retry_after = None
                if resp.status_code == 429:
                    try:
                        retry_after = float(resp.headers.get("Retry-After", ""))
                    except ValueError:
                        retry_after = None
                self.outbox.mark_retry(item.id, item.attempts + 1, now)
                self._pause(now, retry_after)
                return sent
            elif resp.status_code in AGENT_WIDE:
                # The key itself was refused: nothing is wrong with this event, so keep
                # the whole queue and check back slowly (the key may be fixed).
                self._note_auth_failure(resp.status_code)
                self.outbox.mark_retry(item.id, item.attempts + 1, now)
                self._pause(now, AUTH_PAUSE)
                return sent
            else:
                reason = f"HTTP {resp.status_code}: {resp.text[:200]}"
                log.error("event %s rejected, dropping it: %s", item.event.type, reason)
                self.outbox.drop(item.id, reason)
        return sent

    # ── heartbeat ─────────────────────────────────────────────────────────────
    def heartbeat_payload(self) -> dict:
        return {
            "agent_version": __version__,
            "facility_name": self.cfg.facility_name,
            "sent_at": self.clock().isoformat(),
            "cameras": [w.report() for w in self.workers()],
        }

    def send_heartbeat(self) -> bool:
        try:
            resp = self.client.post(self._url("/api/agent/heartbeat"), headers=self._headers,
                                    json=self.heartbeat_payload())
        except httpx.HTTPError as exc:
            log.warning("heartbeat failed (%s)", exc.__class__.__name__)
            return False
        if not resp.is_success:
            self._note_auth_failure(resp.status_code)
            log.warning("heartbeat rejected: HTTP %s", resp.status_code)
            if resp.status_code in AGENT_WIDE:
                self._pause(self.clock(), AUTH_PAUSE)
        return resp.is_success

    # ── loop ──────────────────────────────────────────────────────────────────
    def run_forever(self, stop: threading.Event) -> None:
        next_heartbeat = self.clock()
        while not stop.is_set():
            try:
                paused = self.paused_until is not None and self.clock() < self.paused_until
                if self.clock() >= next_heartbeat and not paused:
                    self.send_heartbeat()
                    next_heartbeat = self.clock() + timedelta(seconds=HEARTBEAT_SECONDS)
                self.run_once()
            except Exception:                         # noqa: BLE001 - never kill the uploader
                log.exception("uploader error")
            stop.wait(0.5)

    def close(self) -> None:
        self.client.close()
