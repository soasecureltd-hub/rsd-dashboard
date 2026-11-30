"""Check every demo clip triggers exactly what it should: python -m agent.demo.acceptance [--runs 3]

Each clip is played once through the real pipeline (real detector, no upload),
as fast as the CPU allows, with time taken from the clip itself. A clip passes
when the set of outcomes equals its ``expect`` list in demo.yaml. Outcomes are
event types, plus ``people_in`` / ``people_out`` when a counting line counted.
"""
import argparse
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import cv2

from agent.cli import DEMO_CONFIG
from agent.config import AgentConfig, CameraConfig, load_config
from agent.detector import OnnxPersonDetector
from agent.pipeline import CameraWorker
from agent.sources import FileSource


class ClipSource:
    """Reads a clip once, unpaced, and tells the clock how far into the clip it is."""

    def __init__(self, path: str):
        self.inner = FileSource(path, loop=False, pace=False)
        self.fps = self.inner.cap.get(cv2.CAP_PROP_FPS) or 25.0
        self.index = 0
        self.ended = False

    def read(self):
        frame = self.inner.read()
        if frame is None:
            self.ended = True
        else:
            self.index += 1
        return frame

    def close(self):
        self.inner.close()


def outcome_tokens(events, counts: dict) -> set:
    tokens = {e.type for e in events}
    if any(c.get("in", 0) > 0 for c in counts.values()):
        tokens.add("people_in")
    if any(c.get("out", 0) > 0 for c in counts.values()):
        tokens.add("people_out")
    return tokens


def check(expect: list, got: set) -> tuple[bool, str]:
    missing, extra = set(expect) - got, got - set(expect)
    if not missing and not extra:
        return True, "ok"
    parts = []
    if missing:
        parts.append("missing: " + ", ".join(sorted(missing)))
    if extra:
        parts.append("unexpected: " + ", ".join(sorted(extra)))
    return False, "; ".join(parts)


def run_clip(cfg: AgentConfig, cam: CameraConfig) -> tuple[bool, str]:
    path = Path(str(cam.source))
    if not path.exists():
        return False, f"MISSING {path.name} - see agent/demo/README.md"
    source = ClipSource(str(path))
    # Same schedule as --demo: demo.yaml's simulate_hour arms night-only zones.
    start = datetime.now(cfg.tz)
    clock = lambda: start + timedelta(seconds=source.index / source.fps)  # noqa: E731
    events = []
    worker = CameraWorker(cam, cfg, OnnxPersonDetector(cfg.model.path, cfg.model.input_size,
                                                       cfg.model.score_threshold),
                          events.append, source=source, clock=clock)
    try:
        while not source.ended:
            worker.step()
    finally:
        source.close()
    counts = worker.rules.counts if worker.rules else {}
    return check(cam.expect, outcome_tokens(events, counts))


def main(argv: Optional[list] = None) -> int:
    p = argparse.ArgumentParser(prog="python -m agent.demo.acceptance")
    p.add_argument("--config", type=Path, default=DEMO_CONFIG)
    p.add_argument("--runs", type=int, default=1)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    cfg = load_config(args.config)
    if not cfg.model.path.exists():
        raise SystemExit("model missing: python -m agent.models.download")

    all_ok = True
    for run in range(1, args.runs + 1):
        print(f"\nRun {run} of {args.runs}")
        for cam in cfg.cameras:
            ok, msg = run_clip(cfg, cam)
            all_ok &= ok
            print(f"  {'PASS' if ok else 'FAIL'}  {cam.key:<16} {msg}")
    print("\nall clips passed" if all_ok else "\nsome clips failed")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
