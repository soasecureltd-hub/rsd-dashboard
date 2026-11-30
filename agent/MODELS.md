# Detection models

Only models whose code **and** weights allow commercial use go here. Ultralytics
YOLOv5/v8/11 are AGPL-3.0 and are not used.

| Model | Use | Source | Licence | SHA-256 | Speed* |
|---|---|---|---|---|---|
| YOLOX-Tiny (`yolox_tiny.onnx`, 416×416) | **default** | [YOLOX release 0.1.1rc0](https://github.com/Megvii-BaseDetection/YOLOX/releases/tag/0.1.1rc0) | Apache-2.0 | `427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7` | 58 ms |
| YOLOX-S (`yolox_s.onnx`, 640×640) | more accurate, for faster laptops | same release | Apache-2.0 | `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063` | 223 ms |

Licence checked 2026-11-30: the YOLOX repository is Apache-2.0 (GitHub reports
`Apache-2.0`; `LICENSE` is the Apache License 2.0) and the ONNX files are
published by the same authors in the repository's own release. The models are
trained on COCO, as is usual for general-purpose detectors.

\*Average of 100 detections on a 640×360 frame, CPU only, Intel Core i7-7500U
(2 cores, 2016), onnxruntime 1.32. Two cameras at 5 fps need 10 detections a
second, so Tiny (~0.6 s of CPU per second) fits on this machine; S (~2.2 s)
does not. On a recent i5/Ryzen 5, S should fit; set `model.path` to it.

`agent/detector.py` adapts the pre/post-processing of the YOLOX demo code
(Apache-2.0, © Megvii) — letterbox, grid decoding, NMS.

Download: `python -m agent.models.download` (Tiny), `... yolox_s`, or `... all`.
