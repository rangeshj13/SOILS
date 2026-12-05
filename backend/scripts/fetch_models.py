"""Download the leaf-disease model at deploy time (model files are not kept in git).

LEAF_MODEL_URL points at leaf_disease.onnx; leaf_disease.json is fetched from the same place
(same URL with .json). Works with a Hugging Face Hub "resolve" link, an S3/R2 public link, or
a GitHub release asset. Skips the download when the files are already present.

Run by hand:  python -m scripts.fetch_models https://huggingface.co/<user>/<repo>/resolve/main/leaf_disease.onnx
"""
import logging
import sys
from pathlib import Path

import httpx

MODEL_DIR = Path(__file__).resolve().parents[1] / "models"
log = logging.getLogger(__name__)


def _download(url: str, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60, connect=15)) as r:
        r.raise_for_status()
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    tmp.replace(dest)


def fetch_leaf_model(url: str) -> bool:
    MODEL_DIR.mkdir(exist_ok=True)
    onnx, meta = MODEL_DIR / "leaf_disease.onnx", MODEL_DIR / "leaf_disease.json"
    if onnx.exists() and meta.exists():
        return False
    base = url[: -len(".onnx")] if url.endswith(".onnx") else url
    try:
        _download(base + ".onnx", onnx)
        _download(base + ".json", meta)
        log.info("downloaded leaf model from %s", base)
        return True
    except Exception:  # noqa: BLE001 - the app still runs with the demo model
        log.exception("could not download the leaf model; Crop Doctor will show demo results")
        return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    fetch_leaf_model(sys.argv[1])
