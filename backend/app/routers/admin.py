import asyncio
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.deps import require_admin
from app.models import AnswerCache, Chunk, Diagnosis, Document, Farmer, Feedback, Job, Message
from app.schemas import DocumentOut
from app.services import answer_cache
from app.services.jobs import enqueue
from app.services.language import search_queries
from app.services.llm import llm
from app.services.retrieval import retrieve

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.post("/documents", response_model=DocumentOut, status_code=202)
async def upload_document(title: str = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted")
    raw = await file.read()
    if len(raw) > settings.max_pdf_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"PDF is larger than {settings.max_pdf_mb} MB")
    if not raw.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="File is not a PDF")
    title = title.strip()[:200]
    if not title:
        raise HTTPException(status_code=400, detail="Title is required")
    out_dir = Path(settings.upload_dir) / "docs"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{uuid.uuid4()}.pdf"
    path.write_bytes(raw)

    doc = Document(title=title, file_path=str(path))
    db.add(doc)
    db.flush()
    enqueue(db, "ingest_document", {"document_id": doc.id})
    db.commit()
    return doc


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(db: Session = Depends(get_db)):
    return db.execute(select(Document).order_by(Document.created_at.desc())).scalars().all()


@router.get("/documents/{document_id}", response_model=DocumentOut)
def read_document(document_id: str, db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


@router.post("/documents/{document_id}/reindex", response_model=DocumentOut, status_code=202)
def reindex_document(document_id: str, db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    doc.status, doc.error = "queued", None
    enqueue(db, "ingest_document", {"document_id": doc.id})
    db.commit()
    return doc


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: str, db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    db.query(Chunk).filter(Chunk.document_id == doc.id).delete()
    Path(doc.file_path).unlink(missing_ok=True)
    db.delete(doc)
    db.commit()
    answer_cache.clear(db)  # cached answers may cite the removed guide


@router.get("/search")
async def search_preview(q: str, k: int = 4):
    """See what the model would be given for a question (for tuning and debugging)."""
    extra = await search_queries(q)
    sources = await asyncio.to_thread(retrieve, q, min(max(k, 1), 10), extra)
    return {"question": q, "searched_as": extra, "sources": sources}


@router.post("/cache/clear")
def clear_cache(db: Session = Depends(get_db)):
    return {"deleted": answer_cache.clear(db)}


@router.get("/metrics")
def metrics(db: Session = Depends(get_db)):
    answers = select(Message).where(Message.role == "assistant").subquery()
    total = db.scalar(select(func.count()).select_from(answers)) or 0
    avg_latency = db.scalar(select(func.avg(answers.c.latency_ms)))
    avg_first = db.scalar(select(func.avg(answers.c.first_token_ms)))
    cache_hits = db.scalar(select(func.count()).select_from(answers).where(answers.c.cache_hit.is_(True))) or 0
    by_model = dict(db.execute(select(answers.c.model, func.count()).group_by(answers.c.model)).all())
    ratings = db.execute(select(Feedback.rating, func.count()).group_by(Feedback.rating)).all()
    rating_counts = {r: c for r, c in ratings}
    rated = sum(rating_counts.values())
    return {
        "farmers": db.scalar(select(func.count(Farmer.id))) or 0,
        "answers": total,
        "avg_latency_ms": round(avg_latency) if avg_latency is not None else None,
        "avg_first_token_ms": round(avg_first) if avg_first is not None else None,
        "cache_hit_rate": round(cache_hits / total, 3) if total else 0,
        "answers_by_model": {str(k): v for k, v in by_model.items()},
        "feedback_positive_rate": round(rating_counts.get(1, 0) / rated, 3) if rated else None,
        "diagnoses": db.scalar(select(func.count(Diagnosis.id))) or 0,
        "diagnoses_by_model": {str(k): v for k, v in db.execute(
            select(Diagnosis.model, func.count()).group_by(Diagnosis.model)).all()},
        "documents": {str(k): v for k, v in db.execute(
            select(Document.status, func.count()).group_by(Document.status)).all()},
        "chunks": db.scalar(select(func.count(Chunk.id))) or 0,
        "answer_cache_entries": db.scalar(select(func.count(AnswerCache.id))) or 0,
        "jobs": {str(k): v for k, v in db.execute(select(Job.status, func.count()).group_by(Job.status)).all()},
        "llm_providers": llm.status(),
    }
