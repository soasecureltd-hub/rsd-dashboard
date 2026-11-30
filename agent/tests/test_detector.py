import math
from pathlib import Path

import numpy as np
import pytest

from agent.detector import FakeDetector, OnnxPersonDetector
from agent.types import Detection

SIZE = 640
STRIDES = (8, 16, 32)
MODEL = Path(__file__).resolve().parents[1] / "models" / "yolox_s.onnx"


def _offset(stride):
    """Index of the first anchor of a stride in YOLOX's flattened output."""
    off = 0
    for s in STRIDES:
        if s == stride:
            return off
        off += (SIZE // s) ** 2


def encode(out, cx, cy, w, h, obj, cls_id, cls_score, stride=16):
    """Write one raw (pre-decode) YOLOX prediction for a box in input pixels."""
    n = SIZE // stride
    gx, gy = int(cx // stride), int(cy // stride)
    i = _offset(stride) + gy * n + gx
    out[0, i, 0] = cx / stride - gx
    out[0, i, 1] = cy / stride - gy
    out[0, i, 2] = math.log(w / stride)
    out[0, i, 3] = math.log(h / stride)
    out[0, i, 4] = obj
    out[0, i, 5 + cls_id] = cls_score


def blank_output():
    n = sum((SIZE // s) ** 2 for s in STRIDES)
    out = np.zeros((1, n, 85), np.float32)
    out[0, :, 2:4] = -10          # tiny boxes everywhere else
    return out


def test_fake_detector_follows_script():
    det = FakeDetector(lambda i: [Detection((i, 0, i + 1, 1), 0.9)] if i % 2 else [])
    assert det.detect(None) == []
    assert det.detect(None) == [Detection((1, 0, 2, 1), 0.9)]


def test_postprocess_decodes_and_filters():
    out = blank_output()
    encode(out, 200, 300, 80, 200, obj=0.95, cls_id=0, cls_score=0.9)               # person
    encode(out, 205, 305, 82, 198, obj=0.9, cls_id=0, cls_score=0.9, stride=32)     # duplicate
    encode(out, 500, 100, 50, 50, obj=0.3, cls_id=0, cls_score=0.5, stride=8)       # weak
    encode(out, 400, 400, 100, 100, obj=0.99, cls_id=2, cls_score=0.99)             # a car
    ratio = 0.5                                      # frame was 1280 wide
    dets = OnnxPersonDetector._postprocess(out, SIZE, ratio, 0.5, 0.45)
    assert len(dets) == 1
    x1, y1, x2, y2 = dets[0].box
    assert (x1, y1, x2, y2) == pytest.approx((320, 400, 480, 800), abs=1)
    assert dets[0].score == pytest.approx(0.95 * 0.9, abs=1e-3)


@pytest.mark.skipif(not MODEL.exists(), reason="model not downloaded (python -m agent.models.download)")
def test_onnx_detector_smoke():
    det = OnnxPersonDetector(MODEL)
    assert isinstance(det.detect(np.zeros((360, 640, 3), np.uint8)), list)
