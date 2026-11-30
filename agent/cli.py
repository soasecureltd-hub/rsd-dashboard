"""python -m agent --config agent.yaml [--demo] [--preview] [--no-upload]"""
import argparse
import logging
import signal
import threading
from pathlib import Path

from agent import __version__
from agent.config import AgentConfig, load_config
from agent.detector import OnnxPersonDetector
from agent.pipeline import CameraWorker

log = logging.getLogger("agent")
DEMO_CONFIG = Path(__file__).resolve().parent / "demo" / "demo.yaml"


def parse_args(argv):
    p = argparse.ArgumentParser(prog="python -m agent", description="RSD Vision on-site agent")
    p.add_argument("--config", type=Path, default=Path("agent.yaml"), help="path to agent.yaml")
    p.add_argument("--demo", action="store_true", help="play the demo clips (agent/demo/demo.yaml)")
    p.add_argument("--preview", action="store_true", help="show a window with what the agent sees")
    p.add_argument("--no-upload", action="store_true", help="don't send anything; print events only")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def build_workers(cfg: AgentConfig, sink, preview: bool) -> list[CameraWorker]:
    if not cfg.model.path.exists():
        raise SystemExit(f"model not found: {cfg.model.path}\n"
                         "download it with: python -m agent.models.download")
    workers = []
    for cam in cfg.cameras:
        # One detector per camera: onnxruntime sessions are not shared across threads here.
        detector = OnnxPersonDetector(cfg.model.path, cfg.model.input_size, cfg.model.score_threshold)
        workers.append(CameraWorker(cam, cfg, detector, sink, preview=preview))
    return workers


def show_previews(workers, stop: threading.Event) -> None:
    import cv2
    import numpy as np

    while not stop.is_set():
        frames = [w.latest_preview for w in workers if w.latest_preview is not None]
        if frames:
            h = min(f.shape[0] for f in frames)
            row = np.hstack([cv2.resize(f, (int(f.shape[1] * h / f.shape[0]), h)) for f in frames])
            cv2.imshow("RSD Vision agent (q to quit)", row)
        if cv2.waitKey(100) & 0xFF == ord("q"):
            stop.set()
    cv2.destroyAllWindows()


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(DEMO_CONFIG if args.demo else args.config)
    if args.demo:
        for cam in cfg.cameras:
            if isinstance(cam.source, str) and "://" not in cam.source:
                cam.loop = True

    stop = threading.Event()
    uploader = None
    if args.no_upload:
        sink = lambda event: None  # noqa: E731 - events are logged by the worker
    else:
        from agent.outbox import Outbox
        from agent.uploader import Uploader

        if not cfg.agent_key:
            raise SystemExit("no agent key: set agent_key in the config or RSD_AGENT_KEY "
                             "(create one on the RSD Cameras page)")
        outbox = Outbox(cfg.outbox_path)
        sink = outbox.put_event

    workers = build_workers(cfg, sink, args.preview)
    if not args.no_upload:
        uploader = Uploader.create(cfg, outbox, lambda: workers)
        threading.Thread(target=uploader.run_forever, args=(stop,), name="uploader", daemon=True).start()

    log.info("RSD Vision agent %s: %d camera(s), facility %s, uploads %s", __version__,
             len(workers), cfg.facility_name or "-", "off" if args.no_upload else cfg.backend_url)
    for w in workers:
        w.start()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        if args.preview:
            show_previews(workers, stop)
        else:
            while not stop.wait(0.5):
                pass
    finally:
        for w in workers:
            w.stop()
        for w in workers:
            w.join(timeout=5)
        if uploader is not None:
            uploader.close()
    log.info("stopped")
    return 0
