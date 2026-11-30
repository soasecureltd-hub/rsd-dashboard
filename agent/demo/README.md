# RSD Vision demo kit

Six short clips, one per capability, so a demo never depends on something
happening on cue. The clips are **not in git**: keep them in the team's shared
drive (folder `RSD Vision demo clips`) and copy them into `agent/demo/clips/`.

## 1. Record the clips

Film with **people who have agreed to be filmed**, somewhere you're **allowed to
film** (your own office or warehouse after hours works well). Use a phone or a
webcam on a tripod: the camera must not move during a clip (except in the
"moved" variant). Landscape, 720p or 1080p, MP4. A fixed, high viewpoint like a
real CCTV camera looks best.

| File | Length | What happens | Triggers |
|---|---|---|---|
| `intrusion_night.mp4` | 30-45 s | Empty storeroom area for ~5 s. One person walks in, stays ~5 s, walks out. Dim lighting if you can. | Person in restricted area (after hours) |
| `loitering.mp4` | 45-60 s | A person walks up to a door and hangs around in front of it for **at least 30 s**, then leaves. | Loitering (zone threshold 20 s) |
| `exit_blocked.mp4` | 60 s | Clear exit for ~10 s. Someone wheels a trolley or stacks boxes in front of it and walks away. Leave it **at least 25 s**, then clear it. | Exit blocked, then back to normal |
| `tamper.mp4` | 45 s | Normal view ~10 s. Cover the lens with a hand or cloth for **at least 20 s**. Uncover. | Camera covered, then back to normal |
| `counting.mp4` | 30-45 s | A doorway seen from the side. 3-4 people walk through, at least one each way, one at a time. | People counted in and out |
| `crowd.mp4` | 30-45 s | 4-5 people gather in one area and stay together for **at least 10 s**. | Over capacity (limit 3) |

Tips: avoid people walking toward the camera straight on (side or 45° views
track best); keep everyone fully in frame; avoid strong backlight.

## 2. Draw the zones on your clips

The zones in `zones/*.json` are placeholders. Redraw each one on your clip:

```
python -m agent.draw_zones --config agent/demo/demo.yaml --camera intrusion_night --name Stores --type restricted --hours 22:00 06:00
python -m agent.draw_zones --config agent/demo/demo.yaml --camera loitering --name "Front door" --type loiter --threshold 20
python -m agent.draw_zones --config agent/demo/demo.yaml --camera exit_blocked --name "Fire exit B" --type exit --threshold 15
python -m agent.draw_zones --config agent/demo/demo.yaml --camera counting --name "Main entrance" --type count_line
python -m agent.draw_zones --config agent/demo/demo.yaml --camera crowd --name Reception --type capacity --max-people 3
```

For **exit_blocked**, the helper saves the clip's first frame as the "clear exit"
reference, so the exit must be clear at the start of the clip. If you redraw,
delete `zones/<key>.json` (and `.png`) first so the reference is taken fresh.
The tamper clip needs no zones.

## 3. Check every clip, three times

```
python -m agent.demo.acceptance --runs 3
```

Every clip must show `PASS` on all three runs. A `FAIL` line says what was
missing or unexpected; usually a zone needs redrawing or a clip needs re-filming
(for example someone stayed in the zone too briefly).

## 4. On stage

Before the meeting:
1. Open the dashboard, log in, and on **Cameras** register an agent called
   "Demo Site laptop" with facility **Demo Site**. Copy the key.
2. Create an assessment for facility **Demo Site** (answers as the client would give them).
3. On the laptop: `set RSD_AGENT_KEY=<key>` (Windows) or `export RSD_AGENT_KEY=<key>`.
4. Wake the backend a minute early (open the dashboard): Render's free plan sleeps.

During the demo:
1. `python -m agent --demo --preview`: a window shows what the agent sees, with
   boxes and zones; the clips loop.
2. Open **Live monitoring**. Within ~10 s, tiles and events appear. Talk through each:
   - *Night intrusion*: "After hours, someone walked into the stores. You get a photo, not hours of footage."
   - *Loitering*: "Someone hanging around the door for over 20 seconds."
   - *Blocked exit*: "A fire exit blocked. Most sites only find out at the next inspection."
   - *Tamper*: "Someone covered a camera. We notice within 15 seconds, and again when it's back."
   - *Counting*: "Footfall in and out of the main entrance, live."
   - *Crowd*: "More people in reception than the limit."
3. Open the Demo Site assessment, then **Key findings**, then **From cameras**:
   "The cameras disagree with what we were told, and here's why." Click
   **Start a new assessment with these**.
4. "Try it yourself": stop the demo (`q` in the preview), and run the agent on the
   laptop webcam (`agent.yaml` with `source: 0` and a zone drawn on the room).

Only alert photos leave the laptop. No video is streamed or stored.
