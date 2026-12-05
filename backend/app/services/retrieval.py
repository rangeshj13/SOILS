"""Crop-guide search over the `chunks` table.

Postgres: pgvector cosine distance with the HNSW index (`embedding <=> :q`).
SQLite (tests): the same scoring done in Python.

A Tamil or Hindi question is searched as written (e5 is multilingual) and, when an LLM is
available, also as an English translation; the best score per chunk wins.
"""
import logging

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models import Chunk, Document
from app.services.embeddings import cosine, embed_query

log = logging.getLogger(__name__)
SNIPPET_CHARS = 1200


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def _search_postgres(db: Session, vec: list[float], limit: int) -> list[dict]:
    rows = db.execute(
        text(
            """
            SELECT c.id, c.page, c.content, d.title, 1 - (c.embedding <=> CAST(:q AS vector)) AS score
            FROM chunks c JOIN documents d ON d.id = c.document_id
            WHERE d.status = 'ready'
            ORDER BY c.embedding <=> CAST(:q AS vector)
            LIMIT :k
            """
        ),
        {"q": _vector_literal(vec), "k": limit},
    ).all()
    return [{"id": r.id, "page": r.page, "content": r.content, "title": r.title, "score": float(r.score)}
            for r in rows]


def _search_python(db: Session, vec: list[float], limit: int) -> list[dict]:
    rows = db.execute(
        select(Chunk.id, Chunk.page, Chunk.content, Chunk.embedding, Document.title)
        .join(Document, Document.id == Chunk.document_id)
        .where(Document.status == "ready")
    ).all()
    scored = [
        {"id": r.id, "page": r.page, "content": r.content, "title": r.title, "score": cosine(vec, r.embedding)}
        for r in rows if r.embedding
    ]
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored[:limit]


def search(db: Session, queries: list[str], k: int | None = None, min_score: float | None = None) -> list[dict]:
    """Best chunks for any of the query phrasings, as {"id","title","page","content","score"}."""
    k = k or settings.retrieval_k
    min_score = settings.retrieval_min_score if min_score is None else min_score
    run = _search_postgres if db.bind.dialect.name == "postgresql" else _search_python
    best: dict[int, dict] = {}
    for q in dict.fromkeys(q.strip() for q in queries if q and q.strip()):
        for hit in run(db, embed_query(q), k * 2):
            if hit["id"] not in best or hit["score"] > best[hit["id"]]["score"]:
                best[hit["id"]] = hit
    hits = sorted(best.values(), key=lambda h: h["score"], reverse=True)
    return [h for h in hits if h["score"] >= min_score][:k]


def to_sources(hits: list[dict]) -> list[dict]:
    """The shape stored on messages and sent to the app: title, page, snippet, score."""
    return [
        {"title": h["title"], "page": h["page"], "snippet": h["content"][:SNIPPET_CHARS],
         "score": round(h["score"], 3)}
        for h in hits
    ]


def retrieve(question: str, k: int | None = None, extra_queries: list[str] | None = None) -> list[dict]:
    """Return up to k sources as {"title", "page", "snippet", "score"} dicts."""
    try:
        with SessionLocal() as db:
            return to_sources(search(db, [question, *(extra_queries or [])], k))
    except Exception:  # noqa: BLE001 - search trouble must not break answering
        log.exception("retrieval failed")
        return []
