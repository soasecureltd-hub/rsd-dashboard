# RSD Vision Agent (demo MVP) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An on-site Python agent detects, tracks and applies zone rules to camera video, and sends events and snapshots to the RSD backend. The dashboard shows them live and turns them into camera evidence on Key findings.

**Architecture:** `agent/` is a standalone Python 3.11 package (OpenCV sources, then an ONNX person detector, then the ByteTrack tracker, then rules and health, then a SQLite outbox, then HTTPS upload). The backend gains three tables, an agent-key API (`/api/agent/*`) and a JWT dashboard API (`/api/vision/*`). The React app gains a Live monitoring page, a Cameras settings page and a "From cameras" block in Key findings.

**Tech Stack:**
- **Agent:** opencv-python, onnxruntime, numpy, supervision (ByteTrack only), pydantic 2, PyYAML, httpx, tzdata, pytest.
- **Backend:** the existing FastAPI, SQLAlchemy and Alembic stack.
- **Frontend:** the existing React 18, Vite and axios stack.

**Spec:** `docs/superpowers/specs/2026-11-30-vision-agent-mvp-design.md`. Read it before starting any task.

## Global Constraints

- Branch `split/dashboard-only`. **The user commits code themselves:** at every "Commit" step, stage nothing and do not commit. Print the suggested message, then carry on.
- Python 3.11 is the floor, matching Docker and CI. Use no syntax or wheels newer than 3.11 allows. numpy stays pinned at 2.4.6 in the backend.
- **No Ultralytics or other AGPL code or weights** anywhere in `agent/` or `backend/`. Every model weight's licence is recorded in `agent/MODELS.md` before use.
- Only event snapshots leave the site, with no continuous video. Snapshot JPEGs are at most 1280 px wide, and the backend rejects any over 300 KB.
- Every schedule uses the site's configured IANA timezone, never UTC.
- Rules act on track IDs that have persisted, never on single frames. Each rule raises one event per episode, then waits out a per-zone cooldown (default `cooldown_seconds: 300`).
- Defaults: `process_fps: 5`, `process_width: 640`, loiter `threshold_seconds: 60`, exit `threshold_seconds: 30`, tamper persistence 15 s, heartbeat every 30 s, dashboard poll every 5 s, snapshot cap 500 per agent.
- Camera evidence only **suggests**. Nothing in this plan changes a stored assessment or its scores.
- Event severities are `info`, `attention` and `urgent`. User-facing copy is plain language, so the words z-score, sigma, baseline, anomaly, deviation and feature never appear.
- Agent keys are random, shown once, and stored only as a SHA-256 hash. Snapshot and evidence endpoints check ownership the same way assessments do (404 for another user's data).
- Backend tests run with `cd backend && python -m pytest`; the scratch venv2 works. Agent tests run with `python -m pytest agent/tests` from the repo root. Agent tests never need a model file or a camera; they use `FakeDetector`.

## Review Focus

1. **Midnight-wrapping open hours** (`active_hours: ["22:00", "06:00"]`) must arm the rule at 23:30 and 05:59 and disarm it at 06:00 and 21:59, in the site timezone, including on a DST-change day. Test in Task 3.
2. **A person briefly occluded** (track missing for under 2 s) must not reset their loiter dwell time or cause a second intrusion event. Test in Task 3.
3. **Retried uploads** (same `event_id` sent twice, for example after a timeout where the server did commit) must give exactly one event row and a 200 response both times. Test in Task 9.
4. **The backend is down or asleep during a demo.** Render free cold-starts in about 50 s. The agent keeps detecting, events queue up and arrive in order once it's back, and the preview never freezes. Test in Task 7.
5. **An RTSP camera drops and comes back**: one `camera_offline` event, one `condition_cleared` event, and the worker reconnects without restarting the agent. Test in Task 6, using a fake source.

---

## File map

```
backend/app/config.py                 + production SQLite guard              (T1)
backend/app/models.py                 + VisionAgent, VisionCamera, VisionEvent (T8)
backend/alembic/versions/004_vision.py                                        (T8)
backend/app/security.py               + generate_agent_key, hash_agent_key   (T9)
backend/app/dependencies.py           + get_current_agent                    (T9)
backend/app/rate_limit.py             + agent_auth_limiter                   (T9)
backend/app/vision_schemas.py         pydantic models for both APIs          (T9, T10, T11)
backend/app/vision_crud.py            DB access for vision tables            (T9, T10)
backend/app/routes/agent.py           /api/agent/*  (agent key)              (T9)
backend/app/routes/vision.py          /api/vision/* (JWT)                    (T9, T10, T11)
backend/app/services/vision_evidence.py  evidence -> findings/suggestions    (T11)
backend/tests/test_vision_*.py                                               (T8-T11)

agent/__init__.py  agent/__main__.py  agent/cli.py                           (T2, T6)
agent/requirements.txt  agent/requirements-dev.txt  agent/README.md  agent/MODELS.md
agent/types.py        Detection, Track, Event                                (T2)
agent/config.py       AgentConfig & co, load_config                          (T2)
agent/geometry.py     anchor, point_in_polygon, line side                    (T3)
agent/schedule.py     is_armed(active_hours, now, tz)                        (T3)
agent/rules.py        RuleEngine (restricted, loiter, count_line, capacity)  (T3)
agent/health.py       frame_metrics, scene_similarity, HealthMonitor         (T4)
agent/exit_check.py   ExitMonitor                                            (T4)
agent/detector.py     Detector protocol, FakeDetector, OnnxPersonDetector    (T5)
agent/tracking.py     PersonTracker                                          (T5)
agent/snapshot.py     render_snapshot                                        (T6)
agent/sources.py      FrameSource, open_source                               (T6)
agent/pipeline.py     CameraWorker                                           (T6)
agent/outbox.py       Outbox                                                 (T7)
agent/uploader.py     Uploader                                               (T7)
agent/draw_zones.py   zone helper                                            (T14)
agent/models/download.py                                                     (T5)
agent/demo/demo.yaml  agent/demo/zones/  agent/demo/clips/  agent/demo/README.md  agent/demo/acceptance.py (T14)
agent/tests/...

frontend/src/api/apiClient.js         + visionAPI                            (T12)
frontend/src/utils/usePolling.js                                             (T12)
frontend/src/utils/useSnapshot.js                                            (T12)
frontend/src/pages/Monitoring.jsx  styles/Monitoring.css                     (T12)
frontend/src/components/CameraTile.jsx  EventFeed.jsx                        (T12)
frontend/src/pages/Cameras.jsx  styles/Cameras.css                           (T12)
frontend/src/App.jsx                  + nav items                            (T12)
frontend/src/components/CameraEvidence.jsx  styles/CameraEvidence.css        (T13)
frontend/src/components/KeyFindings.jsx, pages/Dashboard.jsx,
frontend/src/context/AssessmentContext.jsx  + prefill                        (T13)
.github/workflows/ci.yml              + agent job                            (T15)
README.md, DEPLOY.md, DEVELOPMENT.md                                         (T15)
```

---

### Task 1: Refuse SQLite in production (prerequisite)

**Files:**
- Modify: `backend/app/config.py` (inside `_validate_secret`, or a second `@model_validator(mode="after")`)
- Modify: `backend/app/main.py` (startup log line)
- Test: `backend/tests/test_config.py`

**Interfaces:**
- Produces: the `Settings` validator raises `ValueError` when `DEBUG` is false and `DATABASE_URL` starts with `sqlite`.

- [ ] **Step 1: Write the failing tests**

```python
from app.config import Settings
SECRET = "x" * 40

def test_sqlite_refused_in_production():
    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings(DATABASE_URL="sqlite:///./rsd.db", DEBUG=False, JWT_SECRET_KEY=SECRET, _env_file=None)

def test_sqlite_allowed_in_debug():
    assert Settings(DATABASE_URL="sqlite:///./rsd.db", DEBUG=True, JWT_SECRET_KEY=SECRET, _env_file=None).DEBUG

def test_postgres_allowed_in_production():
    s = Settings(DATABASE_URL="postgresql://u:p@h:5432/db", DEBUG=False, JWT_SECRET_KEY=SECRET, _env_file=None)
    assert s.DATABASE_URL.startswith("postgresql")
```

- [ ] **Step 2: Run them.** `cd backend && python -m pytest tests/test_config.py -v`. Expected: `test_sqlite_refused_in_production` FAILS.
- [ ] **Step 3: Implement the guard.** The error message must name `DATABASE_URL` and say that data would be lost on every redeploy. In `main.py`, log `"Database: %s"` with only the dialect (`engine.url.get_backend_name()`), never the URL.
- [ ] **Step 4: Run the full backend suite.** `python -m pytest`. Expected: all pass. CI, docker-compose and the tests already set `DEBUG=True`.
- [ ] **Step 5: Note in `DEPLOY.md`.** Under the Render section, add: "If the service fails to start with a DATABASE_URL error, the variable is missing on Render."
- [ ] **Step 6: Commit.** Suggested message: `fix: refuse to start on SQLite when DEBUG is false`

---

### Task 2: Agent package, types and config

**Files:**
- Create: `agent/__init__.py` (holds `__version__ = "0.1.0"`), `agent/types.py`, `agent/config.py`
- Create: `agent/requirements.txt`. Pin the current releases of opencv-python, onnxruntime, numpy 2.4.6, supervision, pydantic 2.14.4, PyYAML, httpx 0.28.1 and tzdata.
- Create: `agent/requirements-dev.txt` (`-r requirements.txt`, pytest 8.3.4, pip-audit)
- Create: `agent/conftest.py` (empty; puts the repo root on the path), `agent/tests/__init__.py`, `agent/tests/test_config.py`

**Interfaces:**
- Produces (`agent/types.py`, frozen dataclasses):
  - `Detection(box: tuple[float, float, float, float], score: float)` holds x1, y1, x2, y2 in pixels of the processed frame.
  - `Track(track_id: int, box: tuple[float, float, float, float], score: float)`.
  - `Event`, not frozen:
    - `event_id: str` (uuid4 hex, which doubles as the idempotency key), `camera_key: str`, `type: str`, `severity: str`, `zone_name: str | None`;
    - `started_at: datetime` (timezone-aware UTC);
    - `details: dict = {}` and `snapshot_jpeg: bytes | None = None`.
  - The factory `new_event(camera_key, type, severity, zone_name, started_at, details) -> Event` fills in `event_id`.
  - `EVENT_TYPES = ("intrusion", "loitering", "exit_blocked", "over_capacity", "camera_offline", "camera_covered", "camera_blurred", "camera_moved", "condition_cleared")`.
- Produces (`agent/config.py`, pydantic models):
  - `ZoneConfig(name: str, type: Literal["restricted", "loiter", "exit", "count_line", "capacity"], points: list[tuple[float, float]], active_hours: tuple[str, str] | None = None, threshold_seconds: float | None = None, max_people: int | None = None)`
  - `CameraConfig(key: str, name: str, source: str | int, loop: bool = False, zones: list[ZoneConfig] = [], reference_image: Path | None = None)`
  - `ModelConfig(path: Path, input_size: int = 640, score_threshold: float = 0.5)`
  - `AgentConfig(backend_url: str, agent_key: str, timezone: str, facility_name: str | None = None, process_fps: float = 5, process_width: int = 640, cooldown_seconds: int = 300, outbox_path: Path = Path("outbox.db"), model: ModelConfig, cameras: list[CameraConfig])` and its property `tz -> ZoneInfo`.
  - `load_config(path: Path) -> AgentConfig`

- [ ] **Step 1: Write the failing tests** in `agent/tests/test_config.py`. Build each YAML in `tmp_path`.
  - `test_loads_minimal_config`: one webcam camera (`source: 0`). Assert `cfg.cameras[0].source == 0` and `cfg.tz.key == "Africa/Lagos"`.
  - `test_relative_paths_resolve_against_yaml_dir`: `model.path: models/m.onnx`, which equals `tmp_path / "models/m.onnx"`.
  - `test_zone_file_is_merged`: given `zones/gate.json` (`{"zones": [...], "reference_image": "gate.png"}`) next to the YAML, `cameras[0].zones` is loaded and `reference_image` is `tmp_path/"zones/gate.png"`.
  - `test_invalid_values_rejected`, parametrized, each case raising `ValidationError`:
    - a point outside 0–1;
    - a `count_line` without exactly 2 points;
    - a polygon zone with fewer than 3 points;
    - a `capacity` zone without `max_people`;
    - an `exit` zone on a camera with no `reference_image`;
    - `timezone: "Mars/Base"`;
    - `active_hours: ["25:00", "06:00"]`;
    - duplicate camera keys;
    - a camera key that isn't `^[a-z0-9_-]{1,40}$`.
  - `test_defaults_applied`: `zone.threshold_seconds` is 60 for `loiter`, 30 for `exit`, and stays `None` for the others. This is filled in by a validator.
- [ ] **Step 2: Run them.** `python -m pytest agent/tests/test_config.py -v`. Expected: FAIL with an ImportError.
- [ ] **Step 3: Implement `agent/types.py` and `agent/config.py`.**
  - Load zones from `zones/<camera key>.json` next to the YAML when that file exists. Inline `zones` in the YAML are added after those.
  - Read `agent_key` from the environment variable `RSD_AGENT_KEY` when the YAML leaves it empty, so keys can stay out of files.
- [ ] **Step 4: Run them again.** Expected: PASS.
- [ ] **Step 5: Commit.** Suggested message: `feat(agent): package skeleton, event types and config loading`

---

### Task 3: Geometry, schedules and the people rules

**Files:**
- Create: `agent/geometry.py`, `agent/schedule.py`, `agent/rules.py`
- Test: `agent/tests/test_geometry.py`, `agent/tests/test_schedule.py`, `agent/tests/test_rules.py`

**Interfaces:**
- Consumes: `Track`, `Event`, `new_event`, `ZoneConfig` (Task 2).
- Produces:
  - `geometry.anchor(box, frame_size: tuple[int, int]) -> tuple[float, float]` returns the box's bottom-centre, normalised to 0–1.
  - `geometry.point_in_polygon(pt, points) -> bool` (ray casting).
  - `geometry.side_of_line(pt, a, b) -> float` returns the sign of the cross product.
  - `schedule.is_armed(active_hours: tuple[str, str] | None, now: datetime, tz: ZoneInfo) -> bool`. With `None` it always returns `True`. A start later than the end wraps midnight. The start is inclusive and the end exclusive.
  - `rules.RuleEngine(camera_key: str, zones: list[ZoneConfig], tz: ZoneInfo, cooldown_seconds: int, frame_size: tuple[int, int])`, with:
    - `.update(tracks: list[Track], now: datetime) -> list[Event]`;
    - `.counts -> dict[str, dict[str, int]]`, of the form `{line_name: {"in": n, "out": m}}`;
    - `.occupancy -> dict[str, int]`, for each polygon zone;
    - `.set_frame_size(size)`.

**Rule behaviour** (these values are pinned):

| Zone type | Condition | Event raised |
|---|---|---|
| `restricted` | Track's anchor stays inside for at least **1.0 s** while the zone is armed | `intrusion`, `urgent`. Details: `{"track_id", "armed_by_schedule": active_hours is not None}` |
| `loiter` | One track's continuous dwell inside reaches `threshold_seconds` | `loitering`, `attention`. Details: `{"track_id", "dwell_seconds"}` |
| `capacity` | Number of tracks inside is above `max_people` for at least **5.0 s** | `over_capacity`, `attention`. Details: `{"people", "max_people"}` |
| `count_line` | Anchor changes side of the line A→B and its path segment crosses the A–B segment | No event. Left-to-right of A→B (`side_of_line` going from >0 to <0) counts as `"in"`, the reverse as `"out"` |

General rules:
- A track missing for **2.0 s** or less keeps its state, including dwell and side.
- A track missing for longer is forgotten.
- A zone that raised an event stays quiet for `cooldown_seconds`, whichever track is involved.
- A track raises loitering at most once per zone, even after the cooldown.

- [ ] **Step 1: Write the failing tests.** Build tracks with a helper: `walk(track_id, points, t0, step=0.2)` yields a `(now, [Track])` sequence for a 1000×1000 frame. `test_rules.py` must include:
  - `test_intrusion_needs_one_second_inside`: inside for 0.8 s gives no event; inside for 1.2 s gives exactly one `intrusion`.
  - `test_intrusion_respects_open_hours_in_site_timezone`: the zone has `active_hours=["22:00","06:00"]` and `tz=Africa/Lagos`. At 21:30 Lagos time there is no event; at 23:30 Lagos time there is one, with `details["armed_by_schedule"] is True`.
  - `test_cooldown_suppresses_second_intruder`: a second track enters 60 s later and raises no event. One entering 301 s later raises one.
  - `test_loiter_fires_once_at_threshold`: dwell of 59.8 s gives none; 60 s gives one; 200 s still gives only one.
  - `test_short_occlusion_keeps_dwell` (Review Focus 2): the track vanishes for 1.5 s at t=30 s and the event still fires at t=60 s. A gap of 3 s instead resets the dwell, so there's no event at 60 s.
  - `test_capacity_needs_five_seconds_over_limit`: `max_people=2`. Three tracks for 4 s give none; for 5.2 s give one, with `details == {"people": 3, "max_people": 2}`.
  - `test_count_line_in_and_out`: one track crosses left to right and another right to left, giving `counts == {"door": {"in": 1, "out": 1}}`. A track that touches the line and goes back counts nothing.
  - `test_occupancy_reports_people_per_zone`.

  `test_schedule.py` must cover Review Focus 1, parametrized over the wrapping window:
  - 23:30 and 05:59 are armed; 06:00 and 21:59 are not;
  - a non-wrapping window `["08:00","18:00"]`;
  - a DST case: in `Europe/London` on 2026-03-29, 01:30 local time (a time that doesn't exist that day) mustn't raise an error.

  `test_geometry.py` covers the anchor and point-in-polygon on a square, a concave L-shape and a point on an edge (any consistent answer, but no crash).
- [ ] **Step 2: Run them.** `python -m pytest agent/tests/test_geometry.py agent/tests/test_schedule.py agent/tests/test_rules.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement the three modules.** `RuleEngine` keeps per-track state as `{zone_name: entered_at}`, `last_seen` and `last_anchor`, and per-zone state as `cooldown_until` and `over_since`. There's no I/O and no clock reads: time comes only from `now`.
- [ ] **Step 4: Run them again.** Expected: PASS.
- [ ] **Step 5: Commit.** Suggested message: `feat(agent): zone rules for intrusion, loitering, counting and capacity`

---

### Task 4: Camera health and blocked exits

**Files:**
- Create: `agent/health.py`, `agent/exit_check.py`
- Test: `agent/tests/test_health.py`, `agent/tests/test_exit_check.py`

**Interfaces:**
- Consumes: `new_event`, `ZoneConfig` (Task 2).
- Produces:
  - `health.FrameMetrics(brightness: float, contrast: float, sharpness: float)` and `health.frame_metrics(gray: np.ndarray) -> FrameMetrics`. These are the mean, the standard deviation and the variance of the Laplacian.
  - `health.scene_similarity(gray, reference_gray) -> float` returns a value in [0, 1]. Both images are resized to 160×90 and Gaussian-blurred (5×5), then compared by normalised cross-correlation clipped to [0, 1].
  - `health.HealthMonitor(camera_key: str, reference_gray: np.ndarray | None, persist_seconds: float = 15.0)`, with:
    - `.update(gray: np.ndarray | None, now: datetime) -> list[Event]`, where `None` means no frame;
    - `.status -> str`, one of `healthy`, `offline`, `covered`, `blurred` or `moved`;
    - `.report() -> dict`, holding `{"status", "brightness", "contrast", "sharpness", "similarity", "fps"}`, with `fps` set by the worker.
  - `exit_check.ExitMonitor(camera_key: str, zone: ZoneConfig, reference_gray: np.ndarray)`, with `.update(gray, now) -> list[Event]` and `.blocked -> bool`.

**Health conditions** (pinned):
- **`offline`:** no frame for 15 s. Raises `camera_offline` (`urgent`).
- **`covered`:** brightness below 25 or contrast below 10. Raises `camera_covered` (`attention`).
- **`blurred`:** sharpness below 100. When a reference exists, below 0.3 × the reference's sharpness instead. Raises `camera_blurred` (`attention`).
- **`moved`:** only when a reference exists, similarity below 0.5. Raises `camera_moved` (`attention`).
- **Priority** when several apply: offline, then covered, then blurred, then moved.
- **Persistence:** every condition except offline must hold for `persist_seconds` before its event is raised, and it raises once per episode.
- **Recovery:** when the camera returns to healthy, one `condition_cleared` event (`info`) is raised with details `{"cleared_type": "<the earlier event type>", "lasted_seconds": n}`.

**Exit check** (pinned):
- Both images are Gaussian-blurred (5×5). Within the zone mask, a pixel counts as changed when its absolute difference from the reference exceeds 35.
- The exit is blocked when more than 25 % of the zone's pixels have changed.
- `exit_blocked` (`attention`) is raised after `threshold_seconds` of continuous blockage, with details `{"blocked_seconds"}`.
- When the exit clears, `condition_cleared` is raised with `{"cleared_type": "exit_blocked", "lasted_seconds"}`. `lasted_seconds` counts from the moment it first became blocked.

- [ ] **Step 1: Write the failing tests.** Use generated images: a textured random scene (seeded), a black frame, a frame blurred with a 31×31 kernel, the scene shifted by 40 % of its width, and the scene with a solid rectangle pasted over the exit zone.
  - `test_metrics_on_generated_images`: the black frame has brightness below 25; the blurred frame has lower sharpness than the original.
  - `test_similarity_identical_is_high_shifted_is_low`: identical images score above 0.95; shifted scores below 0.5.
  - `test_covered_needs_fifteen_seconds`: 14 s of black frames gives no event; at 15 s there's one `camera_covered`, and none after that.
  - `test_offline_then_restored` (Review Focus 5, monitor side): 16 s of `None` frames gives `camera_offline` (`urgent`). A good frame then gives a `condition_cleared` with `cleared_type == "camera_offline"` and `lasted_seconds >= 16`.
  - `test_priority_covered_over_blurred`.
  - `test_moved_only_with_reference`.
  - `test_exit_blocked_after_threshold_and_cleared`: a box over the zone for 29 s gives nothing; at 30 s it gives `exit_blocked`. Removing the box at 50 s gives `condition_cleared` with `lasted_seconds == pytest.approx(50, abs=0.5)`.
  - `test_person_walking_through_exit_not_blocked`: the box is present for 5 s, then gone. No event.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Use OpenCV for blurring, resizing, the Laplacian and `fillPoly` for the zone mask, with points scaled to the image size.
- [ ] **Step 4: Run them again.** Expected: PASS.
- [ ] **Step 5: Commit.** Suggested message: `feat(agent): camera health, tamper detection and blocked-exit check`

---

### Task 5: Detector, model licence and tracker

**Files:**
- Create: `agent/detector.py`, `agent/tracking.py`, `agent/models/download.py`, `agent/MODELS.md`
- Modify: add `agent/models/*.onnx` to `.gitignore`
- Test: `agent/tests/test_detector.py`, `agent/tests/test_tracking.py`

**Interfaces:**
- Consumes: `Detection` and `Track` (Task 2).
- Produces:
  - `detector.Detector` (Protocol) with `detect(frame_bgr: np.ndarray) -> list[Detection]`.
  - `detector.FakeDetector(script: Callable[[int], list[Detection]])` returns `script(call_index)`. Tests in this and later tasks use it.
  - `detector.OnnxPersonDetector(model_path: Path, input_size: int = 640, score_threshold: float = 0.5, nms_iou: float = 0.45)` returns person class detections only (COCO id 0), with boxes in the input frame's pixels.
  - `tracking.PersonTracker(frame_rate: float)` with `.update(detections: list[Detection]) -> list[Track]`. It wraps `supervision.ByteTrack`, and the only supervision types used are `sv.Detections` and `sv.ByteTrack`.
  - `python -m agent.models.download` fetches the default model into `agent/models/` and verifies its SHA-256.

- [ ] **Step 1: Choose and record the model.**
  - The default is **YOLOX-S** in the ONNX release from the Megvii YOLOX repository. YOLOX-Tiny is the fallback for slow laptops.
  - Before using either, confirm the licence of the repository and of the released weights (both expected to be Apache-2.0).
  - Write `agent/MODELS.md` with the model name, source URL, licence, the date checked and the SHA-256.
  - If the weights' licence is not Apache-2.0 or MIT, stop and report back instead of picking a different model.
- [ ] **Step 2: Write the failing tests.**
  - `test_fake_detector_follows_script`.
  - `test_postprocess_decodes_and_filters`: feed `OnnxPersonDetector._postprocess` (a static method holding YOLOX grid decoding, the score threshold, NMS and the scale back to frame pixels) a hand-built output array. One strong person, one duplicate overlapping box, one low-score box and one strong non-person class should give exactly one `Detection`, at the expected pixel box.
  - `test_onnx_detector_smoke`, which runs only when the model file exists (`pytest.mark.skipif`): the detector runs on a blank 640×360 frame and returns a list.
  - `test_tracker_keeps_id_across_frames`: a box moving 5 px per frame over 20 frames keeps one track ID.
  - `test_tracker_new_id_for_new_person`.
- [ ] **Step 3: Run them.** Expected: FAIL, with the smoke test skipped.
- [ ] **Step 4: Implement the detector, tracker and download script.**
  - **Preprocessing** follows YOLOX's demo code: letterbox to `input_size`, pad value 114, BGR channel order, no normalisation.
  - **Post-processing** is the YOLOX grid decode with strides 8, 16 and 32.
  - **Credit:** adapting YOLOX's Apache-2.0 demo code is fine; add an attribution comment and note it in `MODELS.md`.
- [ ] **Step 5: Run them again,** then run the speed check. `python -m agent.models.download`, then `python -m pytest agent/tests/test_detector.py -v`. Expected: PASS, including the smoke test. Then time 100 detections on a 640×360 frame and record the average milliseconds in `MODELS.md`. Under 150 ms means 2 cameras at 5 fps are feasible. If it's slower, record the YOLOX-Tiny figure too.
- [ ] **Step 6: Commit.** Suggested message: `feat(agent): ONNX person detector (YOLOX, Apache-2.0) and ByteTrack tracker`

---

### Task 6: Sources, snapshots, the camera worker and the CLI

**Files:**
- Create: `agent/sources.py`, `agent/snapshot.py`, `agent/pipeline.py`, `agent/cli.py`, `agent/__main__.py`
- Test: `agent/tests/test_sources.py`, `agent/tests/test_snapshot.py`, `agent/tests/test_pipeline.py`

**Interfaces:**
- Consumes: Tasks 2 to 5. The `Outbox.put_event` signature comes from Task 7. For now, the worker takes any `sink: Callable[[Event], None]`.
- Produces:
  - **`sources.FrameSource`** (Protocol): `read() -> np.ndarray | None` and `close()`.
  - **`sources.open_source(camera: CameraConfig) -> FrameSource`**:
    - files are paced to their own fps in real time and loop when `camera.loop` is set;
    - an integer source is a webcam index;
    - `rtsp://`, `rtsp`, `http` and `https` sources reconnect after a failed read, retrying every 5 s; `read()` returns `None` while disconnected and never raises.
  - **`snapshot.render_snapshot(frame_bgr, tracks: list[Track], zones: list[ZoneConfig], highlight_zone: str | None) -> bytes`** returns a JPEG at quality 80, downscaled to at most 1280 px wide, with boxes and track IDs drawn and the highlighted zone filled at 30 % alpha.
  - **`pipeline.CameraWorker(camera: CameraConfig, cfg: AgentConfig, detector: Detector, sink: Callable[[Event], None], source: FrameSource | None = None, clock: Callable[[], datetime] = utc_now)`**, a `threading.Thread`:
    - processes a frame every `1 / process_fps`, scaled to `process_width`;
    - runs the health check once a second;
    - attaches `render_snapshot` to every event except `condition_cleared`;
    - exposes `.latest_preview -> np.ndarray | None`, `.report() -> dict` (the heartbeat camera entry; see Task 7), `.stop()` and `.step()`. `step()` is one iteration, used by tests without the thread.
  - **`cli.main(argv) -> int`** handles `python -m agent --config agent.yaml [--demo] [--preview] [--no-upload]`. `--demo` uses `agent/demo/demo.yaml` and forces `loop: true` on file sources. The preview window runs on the main thread with `cv2.imshow`, and `q` or Ctrl-C stops the agent cleanly.

- [ ] **Step 1: Write the failing tests.**
  - `test_snapshot_is_small_jpeg`: rendering a 1920×1080 frame starts with `b"\xff\xd8"`, decodes to a width of 1280 and is under 300 000 bytes.
  - `test_file_source_loops`: a 10-frame video written with `cv2.VideoWriter` into `tmp_path`, read 25 times with `loop=True`, never returns `None`.
  - `test_rtsp_source_returns_none_while_down`: patch `cv2.VideoCapture` with a fake that fails, then succeeds. `read()` returns `None`, then a frame, and never raises.
  - `test_worker_end_to_end_with_fake_detector`: the source is a fake producing a textured frame; the `FakeDetector` scripts a person walking into a restricted zone; the clock is fake and advances 0.2 s per step. After 10 `step()` calls, the sink received exactly one `intrusion`, with a JPEG snapshot.
  - `test_worker_survives_camera_drop` (Review Focus 5): the fake source returns `None` for 16 s of fake time, then frames. The sink gets `camera_offline`, then `condition_cleared`; `step()` never raises; frames are processed again afterwards.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - The RuleEngine, HealthMonitor and one ExitMonitor per exit zone all share the worker's clock.
  - Reference images load in grayscale from `camera.reference_image`.
  - The worker never lets an exception kill its thread: log it and continue.
- [ ] **Step 4: Run them again.** Expected: PASS.
- [ ] **Step 5: Manual check.** `python -m agent --config <webcam yaml> --preview --no-upload` shows boxes and track IDs on the webcam, and printed events appear when walking into a zone.
- [ ] **Step 6: Commit.** Suggested message: `feat(agent): camera worker, sources, snapshots and CLI`

---

### Task 7: Outbox and uploader

**Files:**
- Create: `agent/outbox.py`, `agent/uploader.py`
- Modify: `agent/cli.py`, which connects the outbox and runs the uploader thread unless `--no-upload` is set
- Test: `agent/tests/test_outbox.py`, `agent/tests/test_uploader.py`

**Interfaces:**
- Consumes: `Event` (Task 2) and `CameraWorker.report()` (Task 6).
- Produces:
  - **`outbox.Outbox(path: Path)`**, with:
    - `.put_event(event: Event) -> None`;
    - `.due(now: datetime, limit: int = 20) -> list[OutboxItem]`, oldest first;
    - `.mark_sent(item_id: int)`, `.mark_retry(item_id: int, attempts: int, retry_at: datetime)` and `.drop(item_id: int, reason: str)`;
    - `.pending_count() -> int`.
  - The outbox is SQLite with WAL, safe across threads, and survives a restart.
  - **`OutboxItem(id: int, event: Event, attempts: int)`**.
  - **`uploader.Uploader(cfg: AgentConfig, outbox: Outbox, client: httpx.Client, workers: Callable[[], list[CameraWorker]], clock=utc_now)`**, with `.run_once() -> int` (the number sent), `.send_heartbeat() -> bool` and `.run_forever(stop: threading.Event)`. A heartbeat is sent every 30 s; between heartbeats, it uploads the due events.
  - **Event upload:**
    - `POST {backend_url}/api/agent/events` with header `Authorization: Bearer <agent_key>`;
    - multipart: an `event` field (JSON holding `event_id`, `camera_key`, `type`, `severity`, `zone_name`, `started_at` as ISO 8601 with offset, and `details`), plus an optional `snapshot` file (`snapshot.jpg`, `image/jpeg`).
  - **Heartbeat:** `POST {backend_url}/api/agent/heartbeat` with JSON body `{"agent_version", "facility_name", "sent_at", "cameras": [ {"key", "name", "status", "health": {...}, "zones": [{"name", "type", "points"}], "counts": {...}, "occupancy": {...}} ]}`.
  - **Response handling:**
    - 2xx is sent;
    - 408, 429, 5xx and network errors retry after `min(2 ** attempts, 300)` seconds, honouring `Retry-After` on 429;
    - any other 4xx drops the item with a logged reason;
    - 401 additionally logs `"agent key rejected - check agent_key / RSD_AGENT_KEY"` once.

- [ ] **Step 1: Write the failing tests.** Use `httpx.MockTransport`.
  - `test_outbox_survives_restart`: put 3 events, reopen the same file, and `due()` returns them in order.
  - `test_upload_sends_multipart_with_snapshot`: the handler asserts the bearer header, the JSON fields and the JPEG bytes.
  - `test_backend_down_then_back` (Review Focus 4): the transport raises `ConnectError` for the first 3 calls, and items stay queued with growing `retry_at`. Once it returns 200, all 5 events arrive in `started_at` order and `pending_count() == 0`.
  - `test_4xx_drops_item_5xx_retries`.
  - `test_heartbeat_payload_shape`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Use one `httpx.Client(timeout=15)`. The uploader runs on its own thread, so camera workers never wait on the network.
- [ ] **Step 4: Run them again.** Expected: PASS. Then run the whole agent suite: `python -m pytest agent/tests`.
- [ ] **Step 5: Commit.** Suggested message: `feat(agent): durable outbox and resilient uploader`

---

### Task 8: Backend tables and migration 004

**Files:**
- Modify: `backend/app/models.py`
- Create: `backend/alembic/versions/004_vision.py` (`revision="004"`, `down_revision="003"`)
- Test: `backend/tests/test_migrations.py` (the existing parity test must stay green), `backend/tests/test_vision_models.py`

**Interfaces:**
- Produces three SQLAlchemy models, in the same Column style as `models.py`:
  - **`VisionAgent`** (`vision_agents`):
    - `id`, `user_id` (FK `users.id`, CASCADE, indexed), `name`, `facility_name` (nullable);
    - `key_hash` (String(64), unique, indexed), `key_prefix` (String(12));
    - `created_at`, `last_seen_at` (nullable), `agent_version` (nullable), `revoked` (Boolean, default False).
  - **`VisionCamera`** (`vision_cameras`):
    - `id`, `agent_id` (FK, CASCADE, indexed), `camera_key`, `name`;
    - `zones_json` (JSON), `status`, `health_json` (JSON), `counts_json` (JSON), `occupancy_json` (JSON);
    - `last_snapshot_event_id` (Integer, nullable, no FK, to avoid a circular reference), `updated_at`;
    - UniqueConstraint(`agent_id`, `camera_key`).
  - **`VisionEvent`** (`vision_events`):
    - `id`, `agent_id` (FK, CASCADE, indexed), `camera_id` (FK, CASCADE);
    - `event_uid` (String(32)), `type`, `severity`, `zone_name` (nullable);
    - `started_at` (DateTime tz, indexed), `details_json` (JSON), `snapshot` (LargeBinary, nullable);
    - `acknowledged_at` (nullable), `created_at`;
    - UniqueConstraint(`agent_id`, `event_uid`).
  - `health_json` keeps daily buckets for evidence, in the form `{"daily": {"YYYY-MM-DD": {"observed": seconds, "healthy": seconds}}}`, with the last 14 days kept. Task 9 fills it.

- [ ] **Step 1: Write the failing test.** `test_vision_models.py::test_unique_event_uid_per_agent`: inserting the same `event_uid` twice for one agent raises `IntegrityError`. The same uid on a different agent is fine.
- [ ] **Step 2: Run the test and the migration parity test.** Expected: the new test fails, and parity fails once the models exist but before the migration does.
- [ ] **Step 3: Implement the models and the migration.** Use named constraints, as migration 003 does, so SQLite batch mode works.
- [ ] **Step 4: Run the full backend suite.** `python -m pytest`. Expected: all pass, including `test_migrations`.
- [ ] **Step 5: Commit.** Suggested message: `feat(backend): vision agent, camera and event tables (migration 004)`

---

### Task 9: Agent keys and the agent API

**Files:**
- Modify: `backend/app/security.py`, `backend/app/dependencies.py`, `backend/app/rate_limit.py`, `backend/app/main.py` (include the router)
- Create: `backend/app/vision_schemas.py`, `backend/app/vision_crud.py`, `backend/app/routes/agent.py`, `backend/app/routes/vision.py` (only `POST /api/vision/agents` for now)
- Test: `backend/tests/test_vision_agent_api.py`. Add a `make_agent(headers, facility_name=None) -> (agent_id, key)` fixture to `conftest.py`. It goes through `POST /api/vision/agents`, so that endpoint is built in this task as well. It's listed again in Task 10.

**Interfaces:**
- Produces:
  - `security.generate_agent_key() -> tuple[str, str, str]` returns `(key, key_hash, key_prefix)`. The key is `"rsda_" + secrets.token_urlsafe(32)`, the hash is its SHA-256 hex, and the prefix is the key's first 12 characters.
  - `security.hash_agent_key(key) -> str`.
  - `dependencies.get_current_agent(request, authorization header, db) -> VisionAgent`. It returns 401 when the key is missing, unknown or revoked, or when the owning user is inactive. Failures count in `rate_limit.agent_auth_limiter`, a `LoginRateLimiter` keyed with `email="agent"` and the client IP; over the limit, it returns 429 with `Retry-After`. Success sets `last_seen_at`.
  - `vision_crud.create_agent(db, user_id, name, facility_name) -> tuple[VisionAgent, str]`, `vision_crud.record_heartbeat(db, agent, payload: HeartbeatIn, now) -> None` and `vision_crud.add_event(db, agent, event: EventIn, snapshot: bytes | None) -> tuple[VisionEvent, bool]`. The bool is True when the event is new.
  - `POST /api/vision/agents` (JWT), with body `{"name": str (1–100), "facility_name": str | None (≤200, stripped)}`, returns `201 {"id", "name", "facility_name", "key", "key_prefix", "created_at"}`. The key appears only in this response.
  - `POST /api/agent/heartbeat` (agent key), with body `HeartbeatIn`, returns `{"ok": true}`. It upserts cameras by key, stores status, health, zones, counts and occupancy, and sets the agent's version. It then adds the elapsed time since the camera's previous heartbeat, capped at 120 s, to today's `observed` bucket in UTC, and to `healthy` as well if the status is `healthy`. Buckets older than 14 days are dropped.
  - `POST /api/agent/events` (agent key, multipart `event` and an optional `snapshot`):
    - returns `201 {"id", "duplicate": false}` for a new event and `200 {"id", "duplicate": true}` for a repeated `event_id`;
    - creates an unknown `camera_key` on the fly;
    - rejects a snapshot over 300 000 bytes with 413, and one that doesn't start with `FF D8` with 415;
    - validates `type` against the agent's `EVENT_TYPES` list (copied into `vision_schemas.py`) and `severity` against `info`, `attention` and `urgent`, returning 422 otherwise;
    - sets the camera's `last_snapshot_event_id` when a snapshot is stored, then enforces the cap: snapshots beyond the newest 500 for this agent get `snapshot = NULL`.

- [ ] **Step 1: Write the failing tests.**
  - `test_create_agent_returns_key_once`: the key starts with `rsda_`, and the database holds only the hash.
  - `test_agent_endpoints_reject_bad_keys`: a missing key, a wrong key, a revoked key and a JWT used as an agent key all get 401.
  - `test_agent_auth_rate_limited`: the 31st bad attempt from one IP gets 429.
  - `test_heartbeat_creates_cameras_and_health_buckets`: two heartbeats 30 s apart with status `healthy` give `observed == 30` and `healthy == 30`. A 10-minute gap adds only 120.
  - `test_event_with_snapshot_stored`.
  - `test_duplicate_event_id_is_idempotent` (Review Focus 3): the same `event_id` posted twice gives 201 then 200, with the same id and one row.
  - `test_snapshot_limits`: 413 for an oversize snapshot, 415 for a PNG.
  - `test_snapshot_cap_500`: patch the cap to 3 using `monkeypatch` on `vision_crud.SNAPSHOT_CAP`. After 5 events, only the newest 3 still have snapshots.
  - `test_unknown_event_type_422`.
- [ ] **Step 2: Run them.** `python -m pytest tests/test_vision_agent_api.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Reset `agent_auth_limiter` in the existing autouse limiter fixture.
- [ ] **Step 4: Run them again, then the full suite.** Expected: all pass.
- [ ] **Step 5: Commit.** Suggested message: `feat(backend): agent keys and agent API for heartbeats and events`

---

### Task 10: The dashboard vision API

**Files:**
- Modify: `backend/app/routes/vision.py` (already holds `POST /api/vision/agents` from Task 9), `backend/app/vision_crud.py`, `backend/app/vision_schemas.py`, `backend/app/main.py`
- Test: `backend/tests/test_vision_dashboard_api.py`

**Interfaces** (all JWT; another user's resources return 404):
- `GET /api/vision/agents` returns `[{"id", "name", "facility_name", "key_prefix", "created_at", "last_seen_at", "online": last_seen_at within 90 s, "revoked", "camera_count"}]`, newest first, including revoked agents.
- `DELETE /api/vision/agents/{id}` revokes the agent (sets `revoked`, keeps its data) and returns 204.
- `GET /api/vision/cameras?agent_id=` returns `[{"id", "agent_id", "agent_name", "facility_name", "camera_key", "name", "status", "health", "zones", "counts", "occupancy", "updated_at", "last_snapshot_event_id"}]` for cameras of agents that aren't revoked.
- `GET /api/vision/events?after_id=&before_id=&type=&camera_id=&limit=50`:
  - `limit` is between 1 and 100, and results are newest first;
  - `after_id` returns only newer events, for polling; `before_id` gives older pages;
  - each item is `{"id", "camera_id", "camera_name", "agent_name", "type", "severity", "zone_name", "started_at", "details", "has_snapshot", "acknowledged_at"}`.
- `GET /api/vision/events/{id}/snapshot` returns `image/jpeg` with `Cache-Control: private, max-age=3600`, or 404 when there's no snapshot.
- `POST /api/vision/events/{id}/ack` sets `acknowledged_at` (idempotent) and returns the event.

- [ ] **Step 1: Write the failing tests.**
  - `test_list_agents_online_flag`.
  - `test_revoke_blocks_agent_but_keeps_events`.
  - `test_events_polling_after_id`: 3 events, then `after_id` set to the first event's id returns the 2 newer ones.
  - `test_events_filter_by_type_and_camera`.
  - `test_snapshot_download`.
  - `test_ack_is_idempotent`.
  - `test_other_users_cannot_see_anything`: agents, cameras, events, snapshots and ack all return 404 or an empty list for a second user.
  - `test_limit_bounds_422`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again, then the full suite.** Expected: all pass.
- [ ] **Step 5: Commit.** Suggested message: `feat(backend): dashboard API for agents, cameras and events`

---

### Task 11: Camera evidence (findings and suggested answers)

**Files:**
- Create: `backend/app/services/vision_evidence.py`
- Modify: `backend/app/routes/vision.py`, `backend/app/vision_schemas.py`
- Test: `backend/tests/test_vision_evidence.py`

**Interfaces:**
- Consumes: `VisionAgent`, `VisionCamera` and `VisionEvent` (Task 8); `Assessment.input_data`; `findings_service.FIELD_COPY` for field labels.
- Produces:
  - `vision_evidence.build_evidence(input_data: dict, cameras: list[VisionCamera], events: list[VisionEvent], now: datetime, days: int = 7) -> dict`, a pure function.
  - `GET /api/vision/evidence/{assessment_id}` (JWT; 404 if the assessment isn't the caller's) matches the assessment's `facility_name` to the caller's agents that aren't revoked. Matching is case-insensitive and strips whitespace, and `None` matches `None`. The window is the last 7 days ending now.
  - Response:
    ```
    {"has_cameras": bool, "days": 7, "cameras_total": int,
     "healthy_share": float|None, "observed_hours": float,
     "counts": {event_type: n},
     "findings": [{"severity", "headline", "why", "action"}],
     "suggestions": [{"section", "field", "label", "current", "suggested", "reason"}]}
    ```

**Mapping** (pinned; `STEP_WORSE = {"Excellent": "Good", "Good": "Fair", "Fair": "Poor"}`):

| Evidence over the window | Output |
|---|---|
| `healthy_share` = sum of healthy ÷ sum of observed across the window's daily buckets × 100, computed only when observed ≥ 600 s | Suggest `physical_security.cctv_functionality` = `round(healthy_share)`, only if it differs from the current answer by at least 10 points. Reason: `"Cameras were working {x}% of the time over the last 7 days."` |
| At least 1 `intrusion` with `details.armed_by_schedule` | Suggest `access_control.after_hours_security` one step worse (no suggestion if already Poor). Reason: `"{n} after-hours intrusion(s) detected by cameras."` |
| At least 3 `intrusion` events in total | Suggest `access_control.restricted_area_protection` one step worse. Reason: `"{n} people seen in restricted areas."` |
| Exit blocked for at least 600 s in total | Finding (`attention`), headline `"A fire exit was found blocked"`. The total is the sum of `lasted_seconds` on `condition_cleared` events where `cleared_type == "exit_blocked"`, plus `now − started_at` for any `exit_blocked` event with no later clearance on the same camera and zone. |
| Any `camera_covered`, `camera_blurred`, `camera_moved` or `camera_offline` events | Finding, headline `"Camera faults or tampering"`. It is `urgent` when the summed `lasted_seconds` (open episodes counted to now) reaches 1800 s, otherwise `attention`. |

Each finding's `why` and `action` are one plain sentence each, held in a dict in the module. The response is ordered urgent first.

- [ ] **Step 1: Write the failing tests,** all calling `build_evidence` directly, except the last two:
  - `test_no_cameras_means_has_cameras_false_and_nothing_suggested`.
  - `test_cctv_functionality_suggested_only_on_10_point_gap`: measured 67 against an answer of 85 gives a suggestion of 67; measured 80 against 85 gives none.
  - `test_too_little_observation_no_share`.
  - `test_after_hours_intrusion_steps_answer_down`: `Good` becomes `Fair`; `Poor` gives no suggestion.
  - `test_restricted_needs_three`.
  - `test_exit_blocked_total_includes_open_episode`.
  - `test_tamper_urgent_after_30_minutes`.
  - `test_events_outside_window_ignored`.
  - `test_copy_has_no_jargon`, using the same word list as `test_findings.py`.
  - `test_endpoint_matches_facility_case_insensitively` and `test_endpoint_other_user_404` (through the API).
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run them again, then the full suite.** Expected: all pass.
- [ ] **Step 5: Commit.** Suggested message: `feat(backend): camera evidence with findings and suggested answers`

---

### Task 12: Live monitoring and Cameras pages

**Files:**
- Modify: `frontend/src/api/apiClient.js`, `frontend/src/App.jsx`
- Create: `frontend/src/utils/usePolling.js`, `frontend/src/utils/useSnapshot.js`, `frontend/src/pages/Monitoring.jsx`, `frontend/src/components/CameraTile.jsx`, `frontend/src/components/EventFeed.jsx`, `frontend/src/styles/Monitoring.css`, `frontend/src/pages/Cameras.jsx`, `frontend/src/styles/Cameras.css`

**Interfaces:**
- Consumes: the Task 10 endpoints, plus `POST /api/vision/agents` from Task 9.
- Produces:
  - **`visionAPI`** in `apiClient.js`:
    - `listAgents()`, `createAgent({name, facility_name})`, `revokeAgent(id)`;
    - `listCameras()`, `listEvents({afterId, beforeId, type, cameraId, limit})`;
    - `getSnapshot(eventId)`, which uses `{responseType: 'blob'}`;
    - `ackEvent(id)` and `getEvidence(assessmentId)`.
  - **`usePolling(fn, intervalMs, deps)`** calls `fn` straight away, then every `intervalMs` while `document.visibilityState === 'visible'`, and stops on unmount.
  - **`useSnapshot(eventId) -> {url, loading}`** fetches the blob, creates an object URL and revokes it on change or unmount.
  - **Nav:** add the buttons "Live monitoring" (`'monitoring'`) and "Cameras" (`'cameras'`) after History in `App.jsx`.

**Behaviour:**
- **Monitoring page**, laid out as in spec 6.4:
  - polls cameras and new events (`after_id` = newest id held) every 5000 ms;
  - shows the newest 100 events, with filter selects for event type and camera, and a "Load older" button that uses `before_id`;
  - severity badges reuse the risk colours in `utils/risk.js` (urgent is the red used for Critical, attention the amber used for Moderate, info grey), and every badge carries a text label;
  - clicking an event's thumbnail opens a larger view of the snapshot; "✓" acknowledges it, after which the row dims.
- **Event copy:** each event type has its own plain sentence, in a map in `EventFeed.jsx`:
  - `intrusion` is "Person in restricted area "{zone}"";
  - `loitering` is "Someone lingered {n} s at "{zone}"";
  - `exit_blocked` is "Exit "{zone}" blocked";
  - `over_capacity` is "{people} people in "{zone}" (limit {max})";
  - `camera_*` is "Camera covered", "blurred", "moved" or "offline";
  - `condition_cleared` is "Back to normal: {what}".
- **Camera tile:**
  - shows the name, a status dot with its label, the latest snapshot (or "No events yet"), occupancy and the in/out counts;
  - shows a red-bordered "Offline" when the agent is offline (its last heartbeat is more than 90 s old).
- **Empty state,** when there are no agents: "No camera agent connected yet", with a button to the Cameras page.
- **Cameras page:**
  - a form with a name and a facility name (with a datalist suggesting facility names from `riskAPI.listAssessments`);
  - after creating an agent, it shows the key once, in a box with a Copy button and the warning "Copy this key now. It won't be shown again.", plus a 3-line `agent.yaml` snippet;
  - lists the agents with online status and a Revoke button, which asks for confirmation.

- [ ] **Step 1: Build.** `cd frontend && npm run build`. Expected: success with no new warnings.
- [ ] **Step 2: Manual check against the local backend** (run skill or Playwright):
  - register an agent;
  - run `python -m agent --demo` with the key, or post events to the agent API with curl;
  - events appear within about 10 s, snapshots open, acknowledging works;
  - revoking turns the agent offline and stops its uploads (401).
  - Take screenshots for the user.
- [ ] **Step 3: Commit.** Suggested message: `feat(frontend): live monitoring and camera agent settings`

---

### Task 13: "From cameras" in Key findings, with a pre-filled new assessment

**Files:**
- Create: `frontend/src/components/CameraEvidence.jsx`, `frontend/src/styles/CameraEvidence.css`
- Modify: `frontend/src/components/KeyFindings.jsx` (new prop `assessment`; renders `<CameraEvidence>` at the top when `assessment` is set)
- Modify: `frontend/src/pages/Dashboard.jsx`
- Modify: `frontend/src/context/AssessmentContext.jsx` (new state `prefill: null` and action `START_PREFILLED`)

**Interfaces:**
- Consumes: `visionAPI.getEvidence` (Task 12) and the Task 11 response.
- Produces:
  - `START_PREFILLED` with `payload` set to the input data. It sets `prefill` to the payload with the suggestions applied and `activeTab` to `'input'`.
  - `Dashboard` renders `<RiskForm key={prefillKey} initialData={state.prefill} …>` so that the form remounts.
  - After a successful submit, `prefill` goes back to `null`.

**Behaviour:**
- **With no cameras**, `has_cameras` is false and the block renders nothing.
- **With cameras**, the block shows:
  - the heading "From cameras (last 7 days)";
  - a one-line summary: "{cameras_total} cameras · working {healthy_share}% of the time · {n} events";
  - the findings, styled like the existing concern cards;
  - a "Suggested answer changes" table with the columns *Question*, *You answered*, *Cameras suggest* and *Why*.
- **The button** "Start a new assessment with these" dispatches `START_PREFILLED` with `{...assessment.input_data, facility_name}`, with each suggestion applied as `[section][field] = suggested`. A small note follows the button: "Nothing changes until you submit the new assessment."

- [ ] **Step 1: Build.** `npm run build`. Expected: success.
- [ ] **Step 2: Manual check.**
  - Create an assessment for facility "Demo Site" with CCTV functionality at 85.
  - Feed heartbeats in which one of two cameras is offline. A test script posting through the agent API is fine.
  - Key findings shows the block with "Cameras suggest 50".
  - The button opens the form with 50 pre-filled and the other answers unchanged.
  - Submitting creates a new assessment and leaves the old one untouched.
- [ ] **Step 3: Commit.** Suggested message: `feat(frontend): camera evidence on key findings and prefilled reassessment`

---

### Task 14: Zone helper, demo kit and acceptance runner

**Files:**
- Create: `agent/draw_zones.py`, `agent/demo/demo.yaml`, `agent/demo/zones/*.json`, `agent/demo/README.md`, `agent/demo/acceptance.py`, `agent/demo/clips/.gitkeep`
- Modify: `.gitignore` (add `agent/demo/clips/*.mp4`, so clips stay out of git; see the README for where they're kept)
- Test: `agent/tests/test_draw_zones.py` (the pure helpers only), `agent/tests/test_acceptance_spec.py`

**Interfaces:**
- Consumes: `load_config`, `CameraWorker`, `OnnxPersonDetector` and `Outbox` (Tasks 2–7).
- Produces:
  - **`python -m agent.draw_zones --config agent.yaml --camera <key> --name <zone> --type <type> [--hours 22:00 06:00] [--threshold N] [--max-people N]`:**
    - grabs a frame and shows it; left-click adds a point, right-click undoes, Enter saves and Esc cancels;
    - adds the zone to `zones/<key>.json`, replacing any zone with the same name;
    - on the first run for a camera, also saves `zones/<key>.png` as the reference image.
  - Pure helpers: `pixels_to_normalised(points, size) -> list[tuple[float, float]]` and `merge_zone(existing: dict, zone: dict) -> dict`.
  - **`demo.yaml`** has 6 file cameras, one per clip:
    - `intrusion_night.mp4`, `loitering.mp4`, `exit_blocked.mp4`, `tamper.mp4`, `counting.mp4` and `crowd.mp4`;
    - each with `loop: true` and an `expect:` list of event types, for example `["intrusion"]`;
    - for the tamper clip, `["camera_covered", "condition_cleared"]`.
  - **`python -m agent.demo.acceptance [--runs 3]`:**
    - plays each clip once through a `CameraWorker` with the real detector and no upload, at full speed, using the clip's own timestamps as the clock;
    - checks that the event types raised equal `expect` (as a set) and that nothing else is raised;
    - prints a pass/fail table and exits non-zero on failure;
    - for a missing clip, prints `"MISSING <file> - see agent/demo/README.md"` and counts it as failed.

- [ ] **Step 1: Write the failing tests.**
  - `test_pixels_to_normalised`.
  - `test_merge_zone_replaces_same_name`.
  - `test_demo_yaml_is_valid_and_has_expectations`: `load_config` succeeds with the clips absent (file sources are not checked at load time); every camera has a non-empty `expect`; all 6 capabilities from spec section 2 are covered.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Add `expect: list[str] = []` to `CameraConfig`, which the agent ignores.
  - The acceptance clock is `start + frame_index / clip_fps`, so a run is quick and repeatable.
- [ ] **Step 4: Write `agent/demo/README.md`:**
  - a clip shot list: what to film, about 30 to 90 seconds each, consenting people only, a location you're allowed to film;
  - how to draw zones for each clip;
  - where the clips are kept (shared drive, not git);
  - the on-stage script: start the agent with `--demo --preview`, open Live monitoring, the talking point for each clip, then Key findings for the "From cameras" moment, and finally the live webcam for "try it yourself".
- [ ] **Step 5: Run the tests again.** Expected: PASS.
- [ ] **Step 6: Acceptance check.** This needs the clips from the user. Once they're recorded and zoned, run `python -m agent.demo.acceptance --runs 3`. Expected: all 6 pass, 3 times in a row. If the clips aren't available yet, report this step as blocked. Don't fake it.
- [ ] **Step 7: Commit.** Suggested message: `feat(agent): zone helper, demo kit and acceptance runner`

---

### Task 15: CI and docs

**Files:**
- Modify: `.github/workflows/ci.yml`, adding an `agent` job:
  - Python 3.11, with pip caching on `agent/requirements*.txt`;
  - `pip install -r agent/requirements-dev.txt`, then `python -m pytest agent/tests`, then `pip-audit -r agent/requirements.txt`;
  - the `docker` job's `needs` doesn't change.
- Modify: `README.md`, with a short "Camera agent" section linking to `agent/README.md`.
- Modify: `DEVELOPMENT.md`, covering how to run the agent against a local backend.
- Modify: `DEPLOY.md`, noting there's nothing new to configure on Render or Vercel, since migration 004 runs at start-up.
- Create: `agent/README.md`, covering:
  - install (a venv with Python 3.11 on Windows or Linux);
  - `python -m agent.models.download`;
  - registering an agent in Cameras;
  - setting `RSD_AGENT_KEY`;
  - `python -m agent --config agent.yaml --preview`;
  - and a troubleshooting table: a 401 error, the Render cold start, a slow laptop (YOLOX-Tiny, or lower `process_fps`).

- [ ] **Step 1: Validate the workflow YAML** (`python -c "import yaml,sys; yaml.safe_load(open('.github/workflows/ci.yml'))"`). Then run the job's commands locally. Expected: tests pass and pip-audit reports no known vulnerabilities, or any findings are reported to the user.
- [ ] **Step 2: Final verification.**
  - `cd backend && python -m pytest`, `python -m pytest agent/tests`, and `cd frontend && npm run build` all pass.
  - Paste the counts into the hand-over.
- [ ] **Step 3: Commit.** Suggested message: `chore: CI job and docs for the camera agent`
