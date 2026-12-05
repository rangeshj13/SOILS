"""Semantic answer cache.

Only the first question of a conversation is cached, since later answers depend on the
conversation so far. A new question reuses a cached answer when it is in the same language, from
the same district (answers may mention local conditions), and its embedding is almost identical (cosine >= ANSWER_CACHE_MIN_SCORE, default 0.97: "How to
control leaf curl in tomato?" vs "how do I control tomato leaf curl"). Entries expire after
ANSWER_CACHE_TTL_HOURS and are ignored once any crop guide changes after they were written.
Fallback, demo and cut-off answers are never cached.
"""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AnswerCache, Document
from app.services.embeddings import cosine, embed_query

log = logging.getLogger(__name__)
UNCACHEABLE_MODELS = {None, "mock", "fallback-message"}


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:  # SQLite returns naive datetimes
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _oldest_valid(db: Session) -> datetime:
    """Entries older than this are stale: past the TTL or written before the guides last changed."""
    ttl_cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.answer_cache_ttl_hours)
    docs_changed = _aware(db.scalar(select(func.max(Document.updated_at))))
    return max(ttl_cutoff, docs_changed) if docs_changed else ttl_cutoff


def scope_for(district: str | None) -> str:
    return " ".join((district or "").lower().split())[:120]


def lookup(db: Session, question: str, language: str, scope: str = "") -> AnswerCache | None:
    if not settings.answer_cache_enabled:
        return None
    vec = embed_query(question)
    since = _oldest_valid(db)
    if db.bind.dialect.name == "postgresql":
        row = db.execute(
            text(
                """
                SELECT id, 1 - (embedding <=> CAST(:q AS vector)) AS score FROM answer_cache
                WHERE language = :lang AND scope = :scope AND created_at >= :since
                ORDER BY embedding <=> CAST(:q AS vector) LIMIT 1
                """
            ),
            {"q": "[" + ",".join(f"{x:.6f}" for x in vec) + "]", "lang": language, "scope": scope, "since": since},
        ).first()
        best_id, best = (row.id, float(row.score)) if row else (None, 0.0)
    else:
        best_id, best = None, 0.0
        rows = select(AnswerCache).where(AnswerCache.language == language, AnswerCache.scope == scope)
        for entry in db.execute(rows).scalars():
            if _aware(entry.created_at) < since:
                continue
            score = cosine(vec, entry.embedding)
            if score > best:
                best_id, best = entry.id, score
    if best_id is None or best < settings.answer_cache_min_score:
        return None
    entry = db.get(AnswerCache, best_id)
    entry.hits += 1
    db.commit()
    log.info("answer cache hit (%.3f)", best)
    return entry


def store(db: Session, question: str, language: str, answer: str, sources: list, model: str | None,
          scope: str = "") -> None:
    if not settings.answer_cache_enabled or model in UNCACHEABLE_MODELS or not answer.strip():
        return
    if "[The answer was cut off" in answer:
        return
    db.add(AnswerCache(
        language=language, scope=scope, question=question.strip(), embedding=embed_query(question),
        answer=answer, sources=sources, model=model,
    ))
    db.commit()


def clear(db: Session) -> int:
    n = db.execute(delete(AnswerCache)).rowcount or 0
    db.commit()
    return n
