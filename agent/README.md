# RSD Vision agent

A small Python program for a laptop or mini PC at the site. It reads the
site's cameras (or recorded demo clips), detects and tracks people, applies
rules per zone, keeps an eye on camera health, and sends **alerts with a photo**
to RSD. No video leaves the site. It only makes outgoing HTTPS calls, so
nothing needs opening on the site's network.

| Capability | What triggers it |
|---|---|
| Restricted area | A person stays in a `restricted` zone for 1 s |
| Loitering | One person stays in a `loiter` zone for `threshold_seconds` (default 60) |
| Blocked exit | An `exit` zone differs from its clear reference picture for `threshold_seconds` (default 30) |
| Camera fault | No picture for 15 s, or covered / blurred / moved for 15 s |
| People counting | People crossing a `count_line` in and out |
| Over capacity | More than `max_people` in a `capacity` zone for 5 s |

Any zone except count lines and exits can have `active_hours` (e.g. 22:00-06:00, in the
site's timezone) to be watched only during those hours.

## Install (Windows or Linux, Python 3.11+)

```
python -m venv .venv-agent
.venv-agent\Scripts\activate            (Linux/macOS: source .venv-agent/bin/activate)
pip install -r agent/requirements.txt
python -m agent.models.download         (YOLOX-Tiny, ~20 MB; see MODELS.md)
```

Run every command from the repository root.

## Set up a site

1. In RSD, open **Cameras**, then **Register agent**. Use the facility name exactly
   as in that facility's assessments. Copy the key: it is shown only once.
2. Create `agent.yaml` (anywhere, e.g. `C:\rsd\agent.yaml`):

   ```yaml
   backend_url: https://rsd-dashboard.onrender.com
   agent_key: ""                 # or set the RSD_AGENT_KEY environment variable
   timezone: Africa/Lagos        # the site's timezone, for open hours
   facility_name: Warehouse 7
   model:
     path: C:/path/to/RSD/agent/models/yolox_tiny.onnx
   cameras:
     - key: gate                 # lowercase letters, digits, - or _
       name: Gate
       source: rtsp://user:password@192.168.1.20:554/stream1   # or 0 for a webcam, or a video file
     - key: webcam
       name: Laptop webcam
       source: 0
   ```

3. Draw zones on each camera's picture (it opens a window: click points, Enter to save):

   ```
   python -m agent.draw_zones --config C:\rsd\agent.yaml --camera gate --name Stores --type restricted --hours 22:00 06:00
   python -m agent.draw_zones --config C:\rsd\agent.yaml --camera gate --name "Fire exit" --type exit
   ```

   Zones are saved in `zones/<camera>.json` next to `agent.yaml`. The first
   drawing also saves the camera's current picture as its clear reference, so
   draw while exits are clear and the camera is aimed correctly.

4. Start it:

   ```
   set RSD_AGENT_KEY=rsda_...            (Linux/macOS: export RSD_AGENT_KEY=rsda_...)
   python -m agent --config C:\rsd\agent.yaml --preview
   ```

   `--preview` shows what the agent sees (press `q` to quit). `--no-upload`
   runs without sending anything. Alerts wait in a local queue (`outbox.db`)
   whenever the backend can't be reached, and are sent in order once it can.

For the demo with recorded clips, see [demo/README.md](demo/README.md).

## Privacy

- Only an alert's photo (a JPEG under 300 KB, with boxes and zones drawn) and
  its details are sent. There is no continuous video.
- Camera passwords in `agent.yaml` stay on the laptop; logs never print them.
- Revoking the agent on the **Cameras** page stops it immediately.

## Troubleshooting

| Problem | Fix |
|---|---|
| `agent key rejected` in the log | The key is wrong or was revoked: register a new agent and update `RSD_AGENT_KEY`. |
| `upload failed (ConnectError)` at start | Render's free plan sleeps; the first request can take ~50 s. Alerts queue up and are sent once it is awake. |
| Laptop is slow or `Processing` fps on the tile is well under 5 | Use fewer cameras, set `process_fps: 3`, or keep YOLOX-Tiny (the default). YOLOX-S is more accurate but ~4× slower (MODELS.md). |
| A camera shows `Offline` | The agent can't read it; it retries every 5 s. Check the RTSP address in VLC first. |
| `exit zones need a reference_image` | Draw the exit with `agent.draw_zones`, which saves the reference picture. |
| Too many or too few alerts | Redraw the zone tighter, or change `threshold_seconds`. Each zone alerts at most once per `cooldown_seconds` (default 300). |

## Development

`python -m pytest agent/tests`: no model or camera needed (tests use a fake
detector and generated images). The model's licence and speed are recorded in
[MODELS.md](MODELS.md).
