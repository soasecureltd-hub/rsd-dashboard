"""Keeps the same ID on the same person from frame to frame.

A small IoU tracker with constant-velocity prediction: each frame, existing
tracks are moved by their recent velocity, then matched to new detections by
box overlap (best overlap first). Unmatched detections start new tracks;
tracks unseen for ``lost_seconds`` are dropped. That is enough for people
walking at the 5 fps the agent processes, and needs nothing beyond numpy.
"""
from dataclasses import dataclass
from itertools import count

import numpy as np

from agent.types import Detection, Track

MIN_IOU = 0.2


def _iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Pairwise IoU of boxes a (N,4) and b (M,4)."""
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    return np.where(union > 0, inter / np.maximum(union, 1e-9), 0.0)


@dataclass
class _Live:
    track_id: int
    box: np.ndarray
    velocity: np.ndarray
    lost: int = 0


class PersonTracker:
    def __init__(self, frame_rate: float, lost_seconds: float = 2.0):
        self.max_lost = max(1, int(round(frame_rate * lost_seconds)))
        self._tracks: list[_Live] = []
        self._ids = count(1)

    def update(self, detections: list[Detection]) -> list[Track]:
        predicted = [t.box + t.velocity for t in self._tracks]
        det_boxes = np.array([d.box for d in detections], dtype=np.float64).reshape(-1, 4)
        matched_tracks, matched_dets = set(), set()
        pairs = []
        if self._tracks and len(detections):
            iou = _iou_matrix(np.array(predicted), det_boxes)
            for ti, di in sorted(np.ndindex(iou.shape), key=lambda p: -iou[p]):
                if iou[ti, di] < MIN_IOU:
                    break
                if ti in matched_tracks or di in matched_dets:
                    continue
                matched_tracks.add(ti)
                matched_dets.add(di)
                pairs.append((ti, di))

        out = []
        for ti, di in pairs:
            t, new_box = self._tracks[ti], det_boxes[di]
            t.velocity = 0.5 * t.velocity + 0.5 * (new_box - t.box)
            t.box, t.lost = new_box, 0
            out.append(Track(t.track_id, tuple(float(v) for v in new_box), detections[di].score))

        for ti, t in enumerate(self._tracks):
            if ti not in matched_tracks:
                t.lost += 1
                t.box = predicted[ti]
        self._tracks = [t for t in self._tracks if t.lost <= self.max_lost]

        for di, d in enumerate(detections):
            if di not in matched_dets:
                live = _Live(next(self._ids), det_boxes[di], np.zeros(4))
                self._tracks.append(live)
                out.append(Track(live.track_id, tuple(float(v) for v in d.box), d.score))
        return out
