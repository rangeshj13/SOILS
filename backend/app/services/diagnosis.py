"""Leaf image handling and disease prediction.

The model is models/leaf_disease.onnx (MobileNetV3 trained on PlantVillage by
training/train_leaf.py) with its labels and preprocessing in models/leaf_disease.json.
Without those files predict() returns a clearly-labelled demo result.

PlantVillage covers 14 crops. When the farmer says which crop the photo is of, only that crop's
classes are considered; for a crop the model doesn't know (paddy, banana, ...) it says so instead
of guessing.
"""
import io
import json
import logging
import threading
import uuid
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import settings

log = logging.getLogger(__name__)
MODEL_DIR = Path(__file__).resolve().parents[2] / "models"
MODEL_PATH = MODEL_DIR / "leaf_disease.onnx"
META_PATH = MODEL_DIR / "leaf_disease.json"
LOW_CONFIDENCE = 0.6
MAX_SIDE = 1024
TOP_K = 3

# App crop names (lower case, as farmers pick them) -> PlantVillage crop prefix
CROP_ALIASES = {
    "tomato": "Tomato", "potato": "Potato", "maize": "Corn_(maize)", "corn": "Corn_(maize)",
    "chilli": "Pepper,_bell", "chili": "Pepper,_bell", "pepper": "Pepper,_bell", "capsicum": "Pepper,_bell",
    "grape": "Grape", "apple": "Apple", "cherry": "Cherry_(including_sour)", "peach": "Peach",
    "orange": "Orange", "citrus": "Orange", "strawberry": "Strawberry", "soybean": "Soybean",
    "squash": "Squash", "pumpkin": "Squash", "blueberry": "Blueberry", "raspberry": "Raspberry",
}
CROP_NAMES = {"Corn_(maize)": "Maize", "Pepper,_bell": "Pepper / chilli", "Cherry_(including_sour)": "Cherry"}


def pretty_label(cls: str) -> str:
    """'Tomato___Tomato_Yellow_Leaf_Curl_Virus' -> 'Tomato: Yellow leaf curl virus'."""
    crop, _, disease = cls.partition("___")
    crop_name = CROP_NAMES.get(crop, crop.replace("_", " "))
    disease = disease.replace("_", " ").strip()
    if disease.lower().startswith(crop_name.lower() + " "):
        disease = disease[len(crop_name) + 1:]
    disease = disease.replace("  ", " ").strip()
    if disease.lower() == "healthy":
        return f"{crop_name}: Healthy"
    return f"{crop_name}: {disease[:1].upper()}{disease[1:]}"


class _Model:
    def __init__(self):
        import onnxruntime as ort

        self.meta = json.loads(META_PATH.read_text())
        self.classes: list[str] = self.meta["classes"]
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(MODEL_PATH), opts, providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        self.mean = np.array(self.meta["mean"], dtype=np.float32).reshape(3, 1, 1)
        self.std = np.array(self.meta["std"], dtype=np.float32).reshape(3, 1, 1)
        self.name = f"{self.meta.get('architecture', 'onnx')}-plantvillage"

    def preprocess(self, img: Image.Image) -> np.ndarray:
        size, resize = self.meta["input_size"], self.meta.get("resize", 256)
        img = ImageOps.exif_transpose(img).convert("RGB")
        w, h = img.size
        scale = resize / min(w, h)
        img = img.resize((max(size, round(w * scale)), max(size, round(h * scale))), Image.BILINEAR)
        w, h = img.size
        left, top = (w - size) // 2, (h - size) // 2
        img = img.crop((left, top, left + size, top + size))
        x = np.asarray(img, dtype=np.float32).transpose(2, 0, 1) / 255.0
        return ((x - self.mean) / self.std)[None].astype(np.float32)

    def probabilities(self, img: Image.Image) -> np.ndarray:
        logits = self.session.run(None, {self.input_name: self.preprocess(img)})[0][0]
        e = np.exp(logits - logits.max())
        return e / e.sum()


_model: _Model | None = None
_model_lock = threading.Lock()


def get_model() -> _Model | None:
    global _model
    if _model is None and MODEL_PATH.exists() and META_PATH.exists():
        with _model_lock:
            if _model is None:
                try:
                    _model = _Model()
                    log.info("leaf model loaded: %d classes", len(_model.classes))
                except Exception:  # noqa: BLE001 - fall back to the demo result
                    log.exception("could not load leaf model")
    return _model


# Crops the model knows, as farmers would name them, most useful in India first.
DISPLAY_ORDER = [
    ("Tomato", "Tomato"), ("Potato", "Potato"), ("Corn_(maize)", "Maize"), ("Pepper,_bell", "Chilli / capsicum"),
    ("Grape", "Grape"), ("Orange", "Citrus"), ("Apple", "Apple"), ("Soybean", "Soybean"), ("Squash", "Pumpkin"),
    ("Strawberry", "Strawberry"), ("Peach", "Peach"), ("Cherry_(including_sour)", "Cherry"),
    ("Blueberry", "Blueberry"), ("Raspberry", "Raspberry"),
]


def supported_crop_names() -> list[str]:
    model = get_model()
    if not model:
        return []
    prefixes = {c.split("___")[0] for c in model.classes}
    return [name for prefix, name in DISPLAY_ORDER if prefix in prefixes]


def supported_crops() -> list[str]:
    model = get_model()
    if not model:
        return []
    prefixes = {c.split("___")[0] for c in model.classes}
    return sorted({alias for alias, prefix in CROP_ALIASES.items() if prefix in prefixes})


class BadImage(ValueError):
    pass


def save_image(raw: bytes) -> tuple[str, int]:
    """Validate, resize and save as JPEG. Returns (path, stored_bytes)."""
    if len(raw) > settings.max_upload_mb * 1024 * 1024:
        raise BadImage(f"Image is larger than {settings.max_upload_mb} MB")
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise BadImage("File is not a readable image") from exc

    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out_dir = Path(settings.upload_dir) / "leaves"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{uuid.uuid4()}.jpg"
    img.save(path, "JPEG", quality=80, optimize=True)
    return str(path), path.stat().st_size


def predict(image_path: str, crop: str | None = None) -> dict:
    model = get_model()
    if model:
        with Image.open(image_path) as img:
            probs = model.probabilities(img)
        crop_key = (crop or "").strip().lower()
        prefix = CROP_ALIASES.get(crop_key)
        if crop_key and not prefix:
            return {"label": "Crop not covered", "confidence": 0.0, "top_k": [], "model": model.name,
                    "unsupported_crop": crop_key}
        if prefix:
            mask = np.array([c.startswith(prefix + "___") for c in model.classes])
            if mask.any():
                probs = np.where(mask, probs, 0.0)
                probs = probs / probs.sum()
        order = np.argsort(probs)[::-1][:TOP_K]
        top_k = [{"label": pretty_label(model.classes[i]), "confidence": round(float(probs[i]), 4),
                  "class": model.classes[i]} for i in order if probs[i] > 0]
        return {"label": top_k[0]["label"], "confidence": top_k[0]["confidence"], "top_k": top_k,
                "model": model.name}
    top_k = [
        {"label": "Early blight", "confidence": 0.82},
        {"label": "Septoria leaf spot", "confidence": 0.11},
        {"label": "Healthy", "confidence": 0.04},
    ]
    return {"label": top_k[0]["label"], "confidence": top_k[0]["confidence"], "top_k": top_k, "model": "demo"}


def advice(label: str, confidence: float, unsupported_crop: str | None = None) -> str:
    if unsupported_crop:
        crops = ", ".join(supported_crop_names()[:6])
        return (f"The photo check can't recognise {unsupported_crop} diseases yet"
                + (f" (it knows {crops})" if crops else "")
                + ". Please show the plant to your nearest KVK, or describe the problem in Ask.")
    if confidence < LOW_CONFIDENCE:
        return "The app is not sure from this photo. Please show the plant to your nearest KVK."
    if label.lower().endswith("healthy"):
        return "The leaf looks healthy. Keep checking your plants every few days."
    return (
        f"This looks like {label.split(': ', 1)[-1]}. Ask KisanMitra what to do about it, "
        "and confirm with your KVK before spraying anything."
    )
