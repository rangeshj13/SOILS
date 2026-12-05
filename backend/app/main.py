"""KisanMitra API entry point. Run: uvicorn app.main:app --reload"""
import asyncio
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import models  # noqa: F401  (registers tables)
from app.config import settings
from app.db import Base, engine
from app.routers import admin, ask, conversations, diagnose, farmers, feedback, weather

logging.basicConfig(level=logging.INFO)


log = logging.getLogger("kisanmitra")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.auto_create_tables:
        if settings.is_postgres:
            from app.migrate import migrate

            migrate()
        else:
            Base.metadata.create_all(engine)
    if settings.leaf_model_url:
        from scripts.fetch_models import fetch_leaf_model

        await asyncio.to_thread(fetch_leaf_model, settings.leaf_model_url)
    if settings.warm_up_on_start and settings.embedding_backend != "hash":
        from app.services.embeddings import warm_up

        await asyncio.to_thread(warm_up)
    stop = threading.Event()
    if settings.run_worker_in_api:
        import worker

        threading.Thread(target=worker.loop, args=(stop,), name="job-worker", daemon=True).start()
        log.info("job worker running inside the API process")
    yield
    stop.set()


app = FastAPI(title="KisanMitra API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}


for r in (farmers.router, conversations.router, ask.router, diagnose.router, weather.router,
          feedback.router, admin.router):
    app.include_router(r)
