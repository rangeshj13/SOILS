"""Background worker: picks jobs from the Postgres job table and runs them.

Run: python worker.py
Several workers can run at once; FOR UPDATE SKIP LOCKED keeps them from
taking the same job.
"""
import logging
import signal
import time

from app.db import Base, SessionLocal, engine
from app.models import Document
from app.services import answer_cache
from app.services.embeddings import warm_up
from app.services.ingest import ingest
from app.services.jobs import claim_next, mark_done, mark_failed

logging.basicConfig(level=logging.INFO, format="%(asctime)s worker %(levelname)s %(message)s")
log = logging.getLogger("worker")
_running = True


def ingest_document(payload: dict) -> None:
    """PDF -> page text -> chunks -> e5 embeddings -> `chunks` table (see app/services/ingest.py)."""
    with SessionLocal() as db:
        doc = db.get(Document, payload["document_id"])
        if not doc:
            raise ValueError(f"document {payload['document_id']} not found")
        doc.status, doc.error = "processing", None
        db.commit()
        try:
            ingest(db, doc)
            doc.status = "ready"
            db.commit()
        except Exception as exc:
            db.rollback()
            doc = db.get(Document, payload["document_id"])
            doc.status, doc.error = "failed", f"{type(exc).__name__}: {exc}"[:2000]
            db.commit()
            raise
    with SessionLocal() as db:
        answer_cache.clear(db)  # answers written before this guide existed may now be incomplete
    log.info("document %s ready", payload["document_id"])


HANDLERS = {"ingest_document": ingest_document}


def run_once() -> bool:
    """Process one job. Returns False when there was nothing to do."""
    with SessionLocal() as db:
        job = claim_next(db)
        if not job:
            return False
        db.commit()
        job_id, job_type, payload = job.id, job.type, dict(job.payload)

    log.info("running job %s (%s)", job_id, job_type)
    error = None
    try:
        handler = HANDLERS.get(job_type)
        if not handler:
            raise ValueError(f"no handler for job type {job_type}")
        handler(payload)
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}"
        log.exception("job %s failed", job_id)

    with SessionLocal() as db:
        from app.models import Job

        job = db.get(Job, job_id)
        mark_failed(job, error) if error else mark_done(job)
        db.commit()
    return True


def main() -> None:
    from app.config import settings

    if settings.is_postgres:
        from app.migrate import migrate

        migrate()
    else:
        Base.metadata.create_all(engine)
    warm_up()

    def stop(*_):
        global _running
        _running = False
        log.info("stopping after current job")

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    log.info("worker started")
    while _running:
        if not run_once():
            time.sleep(2)


def loop(stop_event) -> None:
    """Worker loop for running inside the API process (RUN_WORKER_IN_API=true)."""
    while not stop_event.is_set():
        try:
            if not run_once():
                stop_event.wait(2)
        except Exception:  # noqa: BLE001 - keep the thread alive (e.g. DB restarting)
            log.exception("worker loop error")
            stop_event.wait(10)


if __name__ == "__main__":
    main()
