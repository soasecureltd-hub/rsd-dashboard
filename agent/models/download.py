"""Download a detection model: python -m agent.models.download [yolox_tiny|yolox_s|all]

Models are not kept in git. Each file is checked against its SHA-256 below;
see agent/MODELS.md for sources and licences.
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

RELEASE = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/"
MODELS = {
    "yolox_tiny": "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7",
    "yolox_s": "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063",
}
DEFAULT = "yolox_tiny"
HERE = Path(__file__).resolve().parent


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(name: str) -> Path:
    target = HERE / f"{name}.onnx"
    if target.exists() and sha256(target) == MODELS[name]:
        print(f"{target.name}: already present")
        return target
    tmp = target.with_suffix(".part")
    print(f"downloading {name}.onnx ...")
    urllib.request.urlretrieve(RELEASE + f"{name}.onnx", tmp)
    digest = sha256(tmp)
    if digest != MODELS[name]:
        tmp.unlink()
        raise SystemExit(f"{name}.onnx: checksum mismatch ({digest}); not saved")
    tmp.replace(target)
    print(f"{target.name}: ok")
    return target


def main(argv=None) -> int:
    args = (argv if argv is not None else sys.argv[1:]) or [DEFAULT]
    names = list(MODELS) if args == ["all"] else args
    for name in names:
        if name not in MODELS:
            raise SystemExit(f"unknown model {name!r}; choose from {', '.join(MODELS)} or all")
        download(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
