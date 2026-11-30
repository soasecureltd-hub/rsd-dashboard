# RSD Vision — on-site camera agent (demo MVP)

Date: 2026-11-30 · Status: draft for approval · Branch: `split/dashboard-only`

## 1. Intent

RSD has no customers yet. The vision work is a **demo MVP**: something the team can put in
front of prospective organisations to show, convincingly and repeatably, what cameras plus RSD
can do and how much further the product can go. We don't yet know which capability customers
will value most, so the MVP shows **range** (several clearly different capabilities) rather than
one deep feature, and it is built on the architecture we would actually deploy, so nothing has
to be thrown away if a pilot says yes.

The differentiator is not "detects people" (every camera vendor does that). It is that
**camera evidence flows into the facility's risk picture**: findings, suggested answer changes,
and a fresh assessment, in the same dashboard the assessor already uses.

## 2. Goals

1. A small Python **agent** that runs on site (a laptop or mini PC, CPU only), reads video,
   detects and tracks people, applies rules per zone, monitors camera health, and sends
   **events + snapshots** to the RSD backend over HTTPS.
2. Six demo capabilities, each with a recorded clip that triggers it every time:
   | # | Capability | What triggers it |
   |---|---|---|
   | 1 | Restricted-zone intrusion | A tracked person enters a "restricted" zone (optionally only outside the zone's open hours) |
   | 2 | Loitering | A tracked person stays in a zone longer than N seconds (default 60) |
   | 3 | Blocked emergency exit | An "exit" zone differs from its saved clear reference image for longer than N seconds (default 30) |
   | 4 | Camera tampering / fault | Feed lost, lens covered (very dark/uniform), blurred, or camera moved (scene no longer matches reference) |
   | 5 | People counting | Tracked people crossing a counting line in/out; reports current occupancy |
   | 6 | Over-capacity | Occupancy of a zone above its configured limit |
3. A **Live monitoring** page in the dashboard: camera tiles with health and latest snapshot
   (zones drawn on top), a live event feed with snapshots, acknowledge/dismiss per event.
4. **Camera evidence in the risk picture:** on a facility's Key findings, a "From cameras" block
   (e.g. "2 of 6 cameras offline for over an hour this week", "3 after-hours intrusions") and
   **suggested answer changes** (e.g. CCTV functionality: you entered 85%, cameras measured 67%).
   One click opens a new assessment pre-filled with the suggestions (reuses `RiskForm initialData`).
5. A one-command **demo mode**: the agent loops the demo clips as if they were live cameras.

## 3. Non-goals (for the MVP)

- Weapon, fire/smoke, face recognition, licence plates, fall detection. They are either
  unreliable with general models (COCO "knife" false alarms), not covered by them ("fire"
  isn't a COCO class), or raise privacy issues we shouldn't demo before a customer asks.
- GPU support, more than 4 cameras per agent, multi-site fleet management, remote agent updates.
- Video recording or streaming video to the cloud. Only event snapshots leave the site.
- Changing the questionnaire score automatically. Camera evidence *suggests*; the assessor decides.
- A zone editor in the dashboard (zones are drawn with a local helper; see 6.4).

## 4. Anti-goals (a failure even if it works)

- A demo that depends on something happening on cue, or that fails on venue Wi-Fi.
- False alarms during a demo. Rules require tracking and persistence (seconds, not single frames).
- Shipping a model whose licence blocks commercial use (Ultralytics YOLOv8 on `main` is AGPL-3.0).
- Overstating: anything estimated is labelled as such, in line with the rest of RSD.

## 5. Approaches considered

- **A. Own lightweight on-site agent** *(chosen)*. Real deployment architecture, our own
  technology, reuses the camera-health ideas on `main`, demo fully under our control. Costs the
  most build time.
- **B. Off-the-shelf NVR software (e.g. Frigate) + a connector.** Fastest, very reliable
  detection, but the vision features are someone else's and behaviours like loitering or blocked
  exits would still need building.
- **C. Process video in the cloud backend (as on `main`).** No install, but the cloud can't reach
  customer cameras, needs paid GPU hosting (Render free can't), and doesn't scale.

Chosen: **A**, because it is the only option that is both impressive and the real thing.

## 6. Design

### 6.1 Shape

```
 site (laptop / mini PC)                                   cloud (existing)
 ┌──────────────────────────────────────────┐   HTTPS     ┌──────────────────────┐
 │ sources: demo clips | webcam | RTSP      │  events,    │ FastAPI on Render    │
 │   → detector (ONNX, CPU) → tracker       │  snapshots, │  /api/agent/*  (key) │
 │   → rules per zone → camera health       │  heartbeat  │  /api/vision/* (JWT) │
 │   → outbox (SQLite) → uploader ──────────┼────────────►│ Postgres (Supabase)  │
 └──────────────────────────────────────────┘             └──────────┬───────────┘
                                                                     │ poll 5 s
                                                          React dashboard (Vercel)
```

The agent only makes outbound HTTPS calls, so no ports open on the customer network.

### 6.2 Agent (`agent/` at repo root, Python 3.11)

- **Sources:** file (looping, for demo mode), webcam index, RTSP URL, via OpenCV. One thread
  per camera; frames processed at a target 5 fps at 640 px width (frames in between are skipped).
- **Detector:** behind a `Detector` interface (`detect(frame) -> [box, class, score]`), run with
  ONNX Runtime on CPU. People only for the MVP. Model: a permissively licensed (Apache-2.0/MIT)
  small detector such as YOLOX-S or RF-DETR-Nano exported to ONNX. **The licence of the exact
  weights is checked and recorded in `agent/MODELS.md` before use.** Swapping the model is a
  config change.
- **Tracker:** ByteTrack via the `supervision` library (MIT), which also provides polygon zones
  and line counters. Rules work on track IDs, never on single frames.
- **Rules:** configured per zone (types: `restricted`, `loiter`, `exit`, `count_line`,
  `capacity`), each with thresholds and optional open hours. Each rule raises an event once per
  episode, then stays quiet for a cooldown (default 5 min) so one incident isn't 50 alerts.
- **Camera health:** every 10 s per camera: connected, fps, brightness, sharpness
  (Laplacian variance), and scene similarity to a saved reference frame. Tamper events when a
  condition persists for 15 s. The thresholds start from the ones on `main`'s camera_service.
- **Time:** all schedule rules use the site's configured timezone (`main` used UTC, a bug).
- **Snapshots:** one JPEG per event (max 1280 px wide, ~150 KB), boxes and zone drawn on it.
- **Outbox:** events and heartbeats go into a local SQLite queue first and are uploaded with
  retry and backoff, so a dropped connection loses nothing and the demo keeps running offline
  (the local preview window still shows detections).
- **Local preview:** an optional OpenCV window showing boxes, track IDs and zones, useful on stage.
- **Config:** one `agent.yaml`: backend URL, agent key, site timezone, facility name, cameras,
  zones (polygons in 0–1 normalised coordinates), rule thresholds.
- **Zone helper:** `python -m agent.draw_zones --camera X` grabs a frame, you click points, it
  writes the polygon and saves the reference image used by `exit` and tamper checks.
- **Demo mode:** `python -m agent --demo` uses `agent/demo/demo.yaml`, which points every camera
  at a clip in `agent/demo/clips/` with zones already drawn.

### 6.3 Backend additions (`backend/app`)

New tables (one Alembic migration):

- `vision_agents`: id, user_id (FK users), name, facility_name, key_hash, created_at,
  last_seen_at, revoked.
- `vision_cameras`: id, agent_id, camera_key (unique per agent), name, zones_json,
  status, health_json, last_snapshot_event_id, updated_at.
- `vision_events`: id, agent_id, camera_id, type, severity (info/attention/urgent), zone_name,
  started_at, details_json, snapshot (bytea, nullable), acknowledged_at, created_at;
  idempotency key from the agent so retried uploads aren't duplicated.

Retention: keep the newest 500 snapshots per agent (about 75 MB, which fits Supabase's free
500 MB alongside the rest); older events keep their row but lose the image.

Agent API (auth: `Authorization: Bearer <agent key>`; keys are random, shown once, stored hashed,
rate-limited like login):

- `POST /api/agent/heartbeat` — camera list, health, zones.
- `POST /api/agent/events` — multipart: event JSON + optional snapshot JPEG.

Dashboard API (existing JWT auth, owner-only like assessments):

- `POST/GET/DELETE /api/vision/agents` — register an agent (returns key once), list, revoke.
- `GET /api/vision/cameras` — tiles with health and latest snapshot URL.
- `GET /api/vision/events?since=&type=&camera=` — feed, newest first, paginated.
- `GET /api/vision/events/{id}/snapshot` — the JPEG (auth header, fetched as a blob like the PDF).
- `POST /api/vision/events/{id}/ack`.
- `GET /api/vision/evidence?facility_name=&days=7` — the summary and suggested answers below.

**Evidence → risk mapping** (`services/vision_evidence.py`, plain rules, unit-tested):

| Camera evidence (last 7 days) | Suggested answer |
|---|---|
| Share of camera-time online and healthy | `cctv_functionality` = that % |
| After-hours intrusions ≥ 1 | `after_hours_security` one step worse, with the count as the reason |
| Restricted-zone intrusions ≥ 3 | `restricted_area_protection` one step worse |
| Exit blocked > 10 min total | `emergency_plan` finding "Exit found blocked" (attention) |
| Tamper events ≥ 1 | finding "Camera tampering or faults" (attention/urgent by duration) |

Suggestions are only ever shown next to the assessor's answer with the reason; nothing changes
a stored assessment.

**Prerequisite:** the open data-loss issue (accounts vanish on redeploy, likely `DATABASE_URL` not
applied on Render) must be fixed first, and the backend must refuse to start on SQLite when
`DEBUG=false`. Events are useless if they disappear.

### 6.4 Frontend additions

- **Live monitoring page** (new nav item):
  ```
  ┌ Live monitoring — Warehouse 7 ───────────── agent: online · 3 cameras ┐
  │ [Gate cam      ] [Loading bay   ] [Fire exit B   ]                      │
  │  ● Healthy        ● Healthy         ▲ Exit blocked                      │
  │  snapshot+zones   snapshot+zones    snapshot+zones                      │
  ├─────────────────────────────────────────────────────────────────────────┤
  │ 22:14  URGENT     Person in restricted zone "Stores"  · Gate cam  [img] ✓│
  │ 22:09  ATTENTION  Loitering 75 s at "Front door"      · Gate cam  [img] ✓│
  │ 21:58  ATTENTION  Fire exit B blocked for 40 s        · Fire exit [img] ✓│
  └─────────────────────────────────────────────────────────────────────────┘
  ```
  Polls every 5 s while visible. Filter by type and camera. Clicking an event opens the snapshot.
- **Agents settings:** register an agent (shows the key once with copy button), list, revoke.
- **Key findings:** a "From cameras" block when the facility has an agent, with the suggested
  answers and a "Start a new assessment with these" button.

### 6.5 Demo kit

- 6 short clips (30–90 s), one per capability, **recorded by the team with consenting people**
  at a location we're allowed to film, so we own them. Night/low-light version of clip 1.
- A demo script in `agent/demo/README.md`: start agent, open dashboard, what to say per clip.
- The live webcam works alongside the clips for "now try it yourself" moments.

### 6.6 Privacy and security

- Only event snapshots leave the site; no continuous video. Optional face blurring on snapshots
  (off by default for the demo, a talking point for "privacy by design").
- Agent keys are scoped to one agent, hashed at rest, revocable; agents can only write events
  for their own cameras.
- Snapshot endpoints check ownership exactly like assessments.
- RTSP credentials stay in `agent.yaml` on site and are never sent to the cloud.

### 6.7 Testing

- Agent: unit tests for each rule using synthetic track sequences (no video needed), health
  checks on generated images, outbox retry; one end-to-end test that runs a short clip through
  the pipeline with a fake detector.
- Backend: pytest for agent auth, idempotent uploads, ownership, retention, evidence mapping.
- Demo acceptance: each clip produces its expected event(s) and no others, three runs in a row.

### 6.8 Performance target

On a recent i5/Ryzen 5 laptop, CPU only: 2 cameras at 5 fps with < 1 s from event to the
agent's outbox, and < 10 s to the dashboard (5 s poll + upload).

## 7. Calls made (not discussed; correct any)

- Agent lives in this repo under `agent/`; the `main` CV code is used as reference, not merged.
- Detector: permissive-licence ONNX model behind an interface (not Ultralytics/AGPL).
- Polling (5 s) instead of WebSockets: simpler and fine on Render free.
- Snapshots stored in Postgres (bytea) with a 500-per-agent cap, not a separate file store.
- Zones drawn with a local helper, not in the dashboard.
- Evidence suggests answers; it never rewrites scores.
- Facility link is the existing free-text `facility_name` for now; it becomes a real Facility
  record if/when the facilities-as-projects idea is built.

## 8. Left to the builder

Exact model choice among permissive options (after a licence check and a quick speed test),
health thresholds, UI styling within the existing dashboard look, and file layout inside `agent/`.

## 9. Suggested order

0. Fix data persistence on Render; refuse SQLite in production.
1. Agent skeleton: sources, detector, tracker, local preview, demo mode.
2. Rules + camera health + outbox, with unit tests.
3. Backend tables, agent API, dashboard API.
4. Live monitoring page and agent settings.
5. Evidence mapping + "From cameras" in Key findings.
6. Demo clips, demo script, acceptance runs.
