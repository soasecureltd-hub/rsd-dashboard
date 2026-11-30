"""Draw a zone on a camera's picture and save it for the agent.

    python -m agent.draw_zones --config agent.yaml --camera gate --name Stores --type restricted \\
        [--hours 22:00 06:00] [--threshold 60] [--max-people 10]

Left-click adds a point, right-click removes the last one, Enter saves, Esc cancels.
Zones go into zones/<camera key>.json next to agent.yaml. The first time a
camera is drawn, its current picture is also saved as zones/<key>.png: the
"clear" reference used by the blocked-exit and camera-moved checks, so draw
while the scene looks as it should (exits clear, camera aimed right).
"""
import argparse
import copy
import json
import sys
from pathlib import Path

import yaml


def pixels_to_normalised(points, size) -> list[tuple[float, float]]:
    w, h = size
    clamp = lambda v: min(max(v, 0.0), 1.0)  # noqa: E731
    return [(round(clamp(x / w), 4), round(clamp(y / h), 4)) for x, y in points]


def merge_zone(existing: dict, zone: dict) -> dict:
    """Return a copy of the zones file with ``zone`` added or replacing the same name."""
    merged = copy.deepcopy(existing)
    zones = merged.setdefault("zones", [])
    for i, z in enumerate(zones):
        if z.get("name") == zone["name"]:
            zones[i] = zone
            break
    else:
        zones.append(zone)
    return merged


def _camera_source(config_path: Path, key: str):
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    for cam in raw.get("cameras") or []:
        if cam.get("key") == key:
            src = cam["source"]
            if isinstance(src, str) and "://" not in src and not src.isdigit():
                src = str((config_path.parent / src).resolve())
            return int(src) if isinstance(src, str) and src.isdigit() else src
    raise SystemExit(f"camera {key!r} not found in {config_path}")


def _grab_frame(source):
    import cv2

    cap = cv2.VideoCapture(source)
    try:
        for _ in range(50):                      # webcams need a few frames to settle
            ok, frame = cap.read()
            if ok:
                last = frame
                if not isinstance(source, int):
                    return frame
        return last if "last" in locals() else None
    finally:
        cap.release()


def _draw(frame, zone_type: str, name: str):
    import cv2
    import numpy as np

    points: list[tuple[int, int]] = []
    needed = 2 if zone_type == "count_line" else 3
    title = f"{name} ({zone_type}) - click points, Enter to save, Esc to cancel"

    def on_mouse(event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN and (zone_type != "count_line" or len(points) < 2):
            points.append((x, y))
        elif event == cv2.EVENT_RBUTTONDOWN and points:
            points.pop()

    cv2.namedWindow(title)
    cv2.setMouseCallback(title, on_mouse)
    try:
        while True:
            img = frame.copy()
            if points:
                pts = np.array(points, np.int32)
                closed = zone_type != "count_line" and len(points) >= 3
                cv2.polylines(img, [pts], closed, (0, 200, 255), 2)
                for p in points:
                    cv2.circle(img, p, 4, (0, 200, 255), -1)
            cv2.imshow(title, img)
            key = cv2.waitKey(30) & 0xFF
            if key in (13, 10) and len(points) >= needed:
                return points
            if key == 27:
                return None
    finally:
        cv2.destroyAllWindows()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m agent.draw_zones", description=__doc__.splitlines()[0])
    p.add_argument("--config", type=Path, default=Path("agent.yaml"))
    p.add_argument("--camera", required=True, help="camera key from agent.yaml")
    p.add_argument("--name", required=True, help="zone name shown in alerts, e.g. Stores")
    p.add_argument("--type", required=True, choices=["restricted", "loiter", "exit", "count_line", "capacity"])
    p.add_argument("--hours", nargs=2, metavar=("START", "END"), help="only active between these times, e.g. 22:00 06:00")
    p.add_argument("--threshold", type=float, help="seconds (loiter default 60, exit default 30)")
    p.add_argument("--max-people", type=int, help="limit for a capacity zone")
    args = p.parse_args(argv)

    import cv2

    frame = _grab_frame(_camera_source(args.config, args.camera))
    if frame is None:
        raise SystemExit("could not read a picture from that camera")
    points = _draw(frame, args.type, args.name)
    if points is None:
        print("cancelled; nothing saved")
        return 1

    h, w = frame.shape[:2]
    zone = {"name": args.name, "type": args.type, "points": [list(pt) for pt in pixels_to_normalised(points, (w, h))]}
    if args.hours:
        zone["active_hours"] = list(args.hours)
    if args.threshold:
        zone["threshold_seconds"] = args.threshold
    if args.max_people is not None:
        zone["max_people"] = args.max_people

    zones_dir = args.config.parent / "zones"
    zones_dir.mkdir(exist_ok=True)
    zones_file = zones_dir / f"{args.camera}.json"
    existing = json.loads(zones_file.read_text(encoding="utf-8")) if zones_file.exists() else {}
    merged = merge_zone(existing, zone)
    if "reference_image" not in merged:
        ref = zones_dir / f"{args.camera}.png"
        cv2.imwrite(str(ref), frame)
        merged["reference_image"] = ref.name
        print(f"saved reference picture {ref}")
    zones_file.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    print(f"saved zone {args.name!r} to {zones_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
