"""POST /ask: answer a question, streamed as Server-Sent Events.

Events, each a JSON object on a `data:` line:
  {"type": "start", "conversation_id", "message_id"}
  {"type": "token", "text"}                      (many)
  {"type": "done", "message_id", "sources", "model", "latency_ms", "cache_hit"}
"""
import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal, get_db
from app.deps import AuthUser, current_user, owned_farmer, require_rate_limit
from app.models import Conversation, Message
from app.schemas import AskRequest
from app.services import answer_cache
from app.services.language import search_queries
from app.services.llm import AllProvidersFailed, llm
from app.services.prompts import SAFE_FALLBACK, build_prompt, build_system
from app.services.retrieval import retrieve

log = logging.getLogger(__name__)
CACHE_REPLAY_WORDS = 6  # cached answers are sent in small pieces so the app's typing view still works

router = APIRouter(tags=["ask"])


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _replay(conv_id: str, answer: Message) -> AsyncIterator[str]:
    """Send an answer that was already generated (a resend from the offline queue)."""

    async def gen():
        yield sse({"type": "start", "conversation_id": conv_id, "message_id": answer.id, "replayed": True})
        yield sse({"type": "token", "text": answer.content})
        yield sse({
            "type": "done", "message_id": answer.id, "sources": answer.sources,
            "model": answer.model, "latency_ms": answer.latency_ms, "cache_hit": answer.cache_hit,
        })

    return gen()


def _cache_lookup(question: str, language: str, scope: str) -> dict | None:
    with SessionLocal() as s:
        entry = answer_cache.lookup(s, question, language, scope)
        if not entry:
            return None
        return {"answer": entry.answer, "sources": entry.sources, "model": entry.model}


def _cache_store(question: str, language: str, scope: str, answer: str, sources: list, model: str | None) -> None:
    with SessionLocal() as s:
        answer_cache.store(s, question, language, answer, sources, model, scope)


@router.post("/ask")
async def ask(req: AskRequest, db: Session = Depends(get_db), user: AuthUser | None = Depends(current_user)):
    farmer = owned_farmer(db, req.farmer_id, user)

    # Resend of a question we already have? Reply from the database, don't call the model again.
    user_msg = None
    if req.client_id:
        user_msg = db.execute(select(Message).where(Message.client_id == req.client_id)).scalar_one_or_none()
        if user_msg:
            answer = db.execute(
                select(Message).where(Message.reply_to == user_msg.id, Message.role == "assistant")
            ).scalar_one_or_none()
            if answer:
                return StreamingResponse(
                    _replay(user_msg.conversation_id, answer), media_type="text/event-stream"
                )

    require_rate_limit(farmer.id)

    if user_msg:
        conv = db.get(Conversation, user_msg.conversation_id)
        if conv.farmer_id != farmer.id:
            raise HTTPException(status_code=409, detail="client_id already used")
    elif req.conversation_id:
        conv = db.get(Conversation, req.conversation_id)
        if not conv or conv.farmer_id != farmer.id:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        conv = Conversation(farmer_id=farmer.id, title=req.question.strip()[:60])
        db.add(conv)
        db.flush()

    resent_id = user_msg.id if user_msg else None
    history = [(m.role, m.content) for m in conv.messages if m.id != resent_id]
    if not user_msg:
        user_msg = Message(
            conversation_id=conv.id, role="user", content=req.question.strip(), client_id=req.client_id
        )
        db.add(user_msg)
    db.commit()

    question = req.question.strip()
    language = farmer.language
    scope = answer_cache.scope_for(farmer.district)
    system = build_system(farmer)
    conv_id, user_msg_id = conv.id, user_msg.id
    cacheable = not history  # later turns depend on the conversation so far
    farmer_snapshot = {"district": farmer.district, "crops": list(farmer.crops or [])}

    async def events():
        started = time.perf_counter()
        first_token_ms = None
        parts: list[str] = []
        model = None
        cache_hit = False
        sources: list[dict] = []
        yield sse({"type": "start", "conversation_id": conv_id})

        cached = None
        if cacheable:
            try:
                cached = await asyncio.to_thread(_cache_lookup, question, language, scope)
            except Exception:  # noqa: BLE001 - the cache is an optimisation only
                log.exception("answer cache lookup failed")
        if cached:
            cache_hit, model, sources = True, cached["model"], cached["sources"]
            words = cached["answer"].split(" ")
            first_token_ms = int((time.perf_counter() - started) * 1000)
            for i in range(0, len(words), CACHE_REPLAY_WORDS):
                piece = " ".join(words[i:i + CACHE_REPLAY_WORDS]) + (" " if i + CACHE_REPLAY_WORDS < len(words) else "")
                parts.append(piece)
                yield sse({"type": "token", "text": piece})
        else:
            extra = await search_queries(question)
            sources = await asyncio.to_thread(retrieve, question, None, extra)
            prompt = build_prompt(farmer_snapshot, question, history, sources)
            try:
                async for provider, chunk in llm.stream(system, prompt):
                    if first_token_ms is None:
                        first_token_ms = int((time.perf_counter() - started) * 1000)
                    model = provider
                    parts.append(chunk)
                    yield sse({"type": "token", "text": chunk})
            except AllProvidersFailed:
                model = "fallback-message"
                parts = [SAFE_FALLBACK]
                yield sse({"type": "token", "text": SAFE_FALLBACK})

        content = "".join(parts).strip()
        latency_ms = int((time.perf_counter() - started) * 1000)
        # The request's session may already be closed, so use a fresh one here.
        with SessionLocal() as s:
            answer = Message(
                conversation_id=conv_id, role="assistant", content=content,
                reply_to=user_msg_id, sources=sources, model=model,
                latency_ms=latency_ms, first_token_ms=first_token_ms, cache_hit=cache_hit,
            )
            s.add(answer)
            s.commit()
            answer_id = answer.id
        yield sse({
            "type": "done", "message_id": answer_id, "sources": sources,
            "model": model, "latency_ms": latency_ms, "cache_hit": cache_hit,
        })
        if cacheable and not cache_hit:
            try:
                await asyncio.to_thread(_cache_store, question, language, scope, content, sources, model)
            except Exception:  # noqa: BLE001
                log.exception("answer cache store failed")

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
