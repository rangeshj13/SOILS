"""Text embeddings for crop-guide search and the answer cache.

Default model: intfloat/multilingual-e5-small (384 dimensions, ~100 languages including Tamil and
Hindi), run on CPU through fastembed/ONNX. e5 expects "query: " and "passage: " prefixes.
The model (~470 MB) downloads on first use into the fastembed cache.

EMBEDDING_BACKEND=hash swaps in a tiny bag-of-words hasher for tests.
"""
import hashlib
import math
import re
import threading
from functools import lru_cache

from app.config import settings
from app.models import EMBEDDING_DIM

E5_MODEL = "intfloat/multilingual-e5-small"
_lock = threading.Lock()
_model = None


def _e5():
    global _model
    with _lock:
        if _model is None:
            from fastembed import TextEmbedding
            from fastembed.common.model_description import ModelSource, PoolingType

            known = {m["model"] for m in TextEmbedding.list_supported_models()}
            if E5_MODEL not in known:
                TextEmbedding.add_custom_model(
                    model=E5_MODEL, pooling=PoolingType.MEAN, normalization=True,
                    sources=ModelSource(hf=E5_MODEL), dim=EMBEDDING_DIM, model_file="onnx/model.onnx",
                )
            _model = TextEmbedding(E5_MODEL)
        return _model


_WORD = re.compile(r"\w+", re.UNICODE)


def _hash_embed(text: str) -> list[float]:
    vec = [0.0] * EMBEDDING_DIM
    for word in _WORD.findall(text.lower()):
        h = int(hashlib.md5(word.encode()).hexdigest(), 16)
        vec[h % EMBEDDING_DIM] += 1.0 if (h >> 9) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if settings.embedding_backend == "hash":
        return [_hash_embed(t) for t in texts]
    return [v.tolist() for v in _e5().embed(texts, batch_size=32)]


def embed_passages(texts: list[str]) -> list[list[float]]:
    return _embed([f"passage: {t}" for t in texts])


@lru_cache(maxsize=2048)
def _embed_query_cached(text: str) -> tuple[float, ...]:
    return tuple(_embed([f"query: {text}"])[0])


def embed_query(text: str) -> list[float]:
    return list(_embed_query_cached(" ".join(text.split())))


def warm_up() -> None:
    """Load the model now rather than on the first question."""
    embed_query("warm up")


def cosine(a: list[float], b: list[float]) -> float:
    """Vectors are normalised, so the dot product is the cosine similarity."""
    return sum(x * y for x, y in zip(a, b))
