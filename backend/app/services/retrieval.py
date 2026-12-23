"""Crop-guide search over the `chunks` table.

Postgres: pgvector cosine distance with the HNSW index (`embedding <=> :q`).
SQLite (tests): the same scoring done in Python.

A Tamil or Hindi question is searched as written (e5 is multilingual) and, when an LLM is
available, also as an English translation; the best score per chunk wins.

Embeddings alone often rank general passages (sprayer safety, photo captions) above the one that
names the pest, so chunks are also ranked by keyword (BM25) and the two rankings are merged with
reciprocal rank fusion. A chunk must still clear the minimum cosine score to be used.
"""
import logging
import math
import re
import threading
from collections import Counter

from sqlalchemy import bindparam, func, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models import Chunk, Document
from app.services.embeddings import cosine, embed_query

log = logging.getLogger(__name__)
SNIPPET_CHARS = 1200
CANDIDATES = 40  # taken from each ranking before merging (pgvector's default hnsw.ef_search is 40)
RRF_K = 60       # standard reciprocal rank fusion constant
BM25_K1, BM25_B = 1.2, 0.75

_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_STOPWORDS = frozenset(
    "a an and are as at be by can do does for from has have how i if in is it me my not of on or should "
    "that the there this to too much what when which will with without you your".split()
)


def _tokens(s: str) -> list[str]:
    """Lower-case words without stop words; a plural "s" is dropped ("borers" matches "borer")."""
    return [
        w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
        for w in _WORD.findall(s.lower()) if w not in _STOPWORDS
    ]


class _KeywordIndex:
    """In-memory BM25 over all ready chunks (title + text)."""

    def __init__(self, rows):
        self.postings: dict[str, list[tuple[int, int]]] = {}
        self.lengths: dict[int, int] = {}
        for r in rows:
            counts = Counter(_tokens(f"{r.title} {r.content}"))
            self.lengths[r.id] = sum(counts.values())
            for word, n in counts.items():
                self.postings.setdefault(word, []).append((r.id, n))
        self.avg_len = (sum(self.lengths.values()) / len(self.lengths)) if self.lengths else 1.0

    def scores(self, query: str) -> dict[int, float]:
        out: dict[int, float] = {}
        for word in set(_tokens(query)):
            hits = self.postings.get(word, [])
            idf = math.log(1 + (len(self.lengths) - len(hits) + 0.5) / (len(hits) + 0.5))
            for chunk_id, n in hits:
                norm = BM25_K1 * (1 - BM25_B + BM25_B * self.lengths[chunk_id] / self.avg_len)
                out[chunk_id] = out.get(chunk_id, 0.0) + idf * n * (BM25_K1 + 1) / (n + norm)
        return out


_index_lock = threading.Lock()
_index: tuple[tuple, _KeywordIndex] | None = None


def _keyword_index(db: Session) -> _KeywordIndex:
    """The current index, rebuilt when guides are added, re-indexed or removed."""
    global _index
    ready = select(func.count(Chunk.id), func.max(Chunk.id), func.max(Document.updated_at)).join(
        Document, Document.id == Chunk.document_id).where(Document.status == "ready")
    version = (str(db.get_bind().url), *db.execute(ready).one())
    with _index_lock:
        if _index is None or _index[0] != version:
            rows = db.execute(
                select(Chunk.id, Chunk.content, Document.title)
                .join(Document, Document.id == Chunk.document_id)
                .where(Document.status == "ready")
            ).all()
            _index = (version, _KeywordIndex(rows))
        return _index[1]


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def _search_postgres(db: Session, vec: list[float], limit: int, keyword_ids: list[int]) -> list[dict]:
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
    if keyword_ids:
        rows += db.execute(
            text(
                """
                SELECT c.id, c.page, c.content, d.title, 1 - (c.embedding <=> CAST(:q AS vector)) AS score
                FROM chunks c JOIN documents d ON d.id = c.document_id
                WHERE d.status = 'ready' AND c.embedding IS NOT NULL AND c.id IN :ids
                """
            ).bindparams(bindparam("ids", expanding=True)),
            {"q": _vector_literal(vec), "ids": keyword_ids},
        ).all()
    return [{"id": r.id, "page": r.page, "content": r.content, "title": r.title, "score": float(r.score)}
            for r in rows]


def _search_python(db: Session, vec: list[float], limit: int, keyword_ids: list[int]) -> list[dict]:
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
    wanted = set(keyword_ids)
    return scored[:limit] + [r for r in scored[limit:] if r["id"] in wanted]


def search(db: Session, queries: list[str], k: int | None = None, min_score: float | None = None) -> list[dict]:
    """Best chunks for any of the query phrasings, as {"id","title","page","content","score"}."""
    k = k or settings.retrieval_k
    min_score = settings.retrieval_min_score if min_score is None else min_score
    run = _search_postgres if db.bind.dialect.name == "postgresql" else _search_python
    queries = list(dict.fromkeys(q.strip() for q in queries if q and q.strip()))

    index = _keyword_index(db)
    keyword: dict[int, float] = {}
    for q in queries:
        for chunk_id, score in index.scores(q).items():
            keyword[chunk_id] = max(score, keyword.get(chunk_id, 0.0))
    limit = max(CANDIDATES, k * 2)
    keyword_ids = sorted(keyword, key=keyword.get, reverse=True)[:limit]

    best: dict[int, dict] = {}
    for q in queries:
        for hit in run(db, embed_query(q), limit, keyword_ids):
            if hit["id"] not in best or hit["score"] > best[hit["id"]]["score"]:
                best[hit["id"]] = hit

    by_meaning = sorted(best, key=lambda i: best[i]["score"], reverse=True)
    fused = {i: 1 / (RRF_K + rank) for rank, i in enumerate(by_meaning, 1)}
    for rank, i in enumerate(keyword_ids, 1):
        if i in fused:
            fused[i] += 1 / (RRF_K + rank)
    order = sorted(fused, key=fused.get, reverse=True)
    return [best[i] for i in order if best[i]["score"] >= min_score][:k]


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
