"""Draw what the agent saw (boxes, track IDs, zones) and encode a JPEG."""
from typing import Optional

import cv2
import numpy as np

from agent.config import ZoneConfig
from agent.types import Track

MAX_WIDTH = 1280
JPEG_QUALITY = 80
ZONE_COLOURS = {          # BGR
    "restricted": (40, 40, 220),
    "loiter": (0, 170, 255),
    "exit": (60, 200, 60),
    "count_line": (255, 200, 0),
    "capacity": (200, 80, 200),
}


def annotate(frame_bgr: np.ndarray, tracks: list[Track], zones: list[ZoneConfig],
             highlight_zone: Optional[str] = None) -> np.ndarray:
    img = frame_bgr.copy()
    h, w = img.shape[:2]
    overlay = img.copy()
    for z in zones:
        pts = np.array([[x * w, y * h] for x, y in z.points], np.int32)
        colour = ZONE_COLOURS[z.type]
        if z.type == "count_line":
            cv2.line(img, tuple(pts[0]), tuple(pts[1]), colour, 2)
        else:
            if z.name == highlight_zone:
                cv2.fillPoly(overlay, [pts], colour)
            cv2.polylines(img, [pts], True, colour, 2)
        cv2.putText(img, z.name, tuple(int(v) for v in pts[0] + [4, 16]),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, colour, 1, cv2.LINE_AA)
    if highlight_zone is not None:
        img = cv2.addWeighted(overlay, 0.3, img, 0.7, 0)
    for t in tracks:
        x1, y1, x2, y2 = (int(v) for v in t.box)
        cv2.rectangle(img, (x1, y1), (x2, y2), (255, 255, 255), 2)
        cv2.putText(img, f"#{t.track_id}", (x1, max(12, y1 - 4)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    return img


def encode_jpeg(img: np.ndarray) -> bytes:
    h, w = img.shape[:2]
    if w > MAX_WIDTH:
        img = cv2.resize(img, (MAX_WIDTH, int(h * MAX_WIDTH / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not ok:
        raise RuntimeError("JPEG encoding failed")
    return buf.tobytes()


def render_snapshot(frame_bgr: np.ndarray, tracks: list[Track], zones: list[ZoneConfig],
                    highlight_zone: Optional[str]) -> bytes:
    return encode_jpeg(annotate(frame_bgr, tracks, zones, highlight_zone))
