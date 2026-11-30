"""Person detection with a YOLOX ONNX model on the CPU.

Pre- and post-processing follow the YOLOX demo code
(github.com/Megvii-BaseDetection/YOLOX, Apache-2.0): letterbox with grey
padding (114), BGR, no normalisation; grid decoding over strides 8/16/32.
"""
from pathlib import Path
from typing import Callable, Optional, Protocol

import cv2
import numpy as np

from agent.types import Detection

PERSON = 0   # COCO class id


class Detector(Protocol):
    def detect(self, frame_bgr: np.ndarray) -> list[Detection]: ...


class FakeDetector:
    """Returns ``script(call_index)``; used by tests and offline demos."""

    def __init__(self, script: Callable[[int], list[Detection]]):
        self.script = script
        self.calls = 0

    def detect(self, frame_bgr) -> list[Detection]:
        out = self.script(self.calls)
        self.calls += 1
        return list(out)


def _nms(boxes: np.ndarray, scores: np.ndarray, iou: float) -> list[int]:
    order = scores.argsort()[::-1]
    keep = []
    while order.size:
        i = order[0]
        keep.append(int(i))
        rest = order[1:]
        x1 = np.maximum(boxes[i, 0], boxes[rest, 0])
        y1 = np.maximum(boxes[i, 1], boxes[rest, 1])
        x2 = np.minimum(boxes[i, 2], boxes[rest, 2])
        y2 = np.minimum(boxes[i, 3], boxes[rest, 3])
        inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
        area = lambda b: (b[..., 2] - b[..., 0]) * (b[..., 3] - b[..., 1])  # noqa: E731
        overlap = inter / (area(boxes[i]) + area(boxes[rest]) - inter + 1e-9)
        order = rest[overlap <= iou]
    return keep


class OnnxPersonDetector:
    def __init__(self, model_path: Path, input_size: Optional[int] = None,
                 score_threshold: float = 0.5, nms_iou: float = 0.45):
        import onnxruntime as ort   # imported here so tests without models stay light

        self.session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        declared = self.session.get_inputs()[0].shape[-1]
        # The exported model fixes its own size (S: 640, Tiny: 416); trust it.
        self.input_size = int(declared) if isinstance(declared, int) else int(input_size or 640)
        self.score_threshold = score_threshold
        self.nms_iou = nms_iou

    def _preprocess(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, float]:
        size = self.input_size
        h, w = frame_bgr.shape[:2]
        ratio = min(size / h, size / w)
        resized = cv2.resize(frame_bgr, (int(w * ratio), int(h * ratio)), interpolation=cv2.INTER_LINEAR)
        padded = np.full((size, size, 3), 114, np.uint8)
        padded[:resized.shape[0], :resized.shape[1]] = resized
        return padded.transpose(2, 0, 1)[None].astype(np.float32), ratio

    @staticmethod
    def _postprocess(output: np.ndarray, input_size: int, ratio: float,
                     score_threshold: float, nms_iou: float) -> list[Detection]:
        grids, strides = [], []
        for stride in (8, 16, 32):
            n = input_size // stride
            ys, xs = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
            grids.append(np.stack((xs, ys), -1).reshape(-1, 2))
            strides.append(np.full((n * n, 1), stride))
        grid, stride = np.concatenate(grids), np.concatenate(strides)

        pred = output[0].astype(np.float64)
        xy = (pred[:, :2] + grid) * stride
        wh = np.exp(np.clip(pred[:, 2:4], -20, 20)) * stride
        scores = pred[:, 4] * pred[:, 5 + PERSON]
        keep = scores >= score_threshold
        if not keep.any():
            return []
        xy, wh, scores = xy[keep], wh[keep], scores[keep]
        boxes = np.concatenate((xy - wh / 2, xy + wh / 2), axis=1) / ratio
        return [Detection(tuple(float(v) for v in boxes[i]), float(scores[i]))
                for i in _nms(boxes, scores, nms_iou)]

    def detect(self, frame_bgr: np.ndarray) -> list[Detection]:
        blob, ratio = self._preprocess(frame_bgr)
        output = self.session.run(None, {self.input_name: blob})[0]
        return self._postprocess(output, self.input_size, ratio, self.score_threshold, self.nms_iou)
