import os
import tempfile

# Configure before the app is imported: SQLite file DB, mock LLM only.
_tmp = tempfile.mkdtemp()
# TEST_DATABASE_URL=postgresql+psycopg://... runs the same tests on Postgres + pgvector.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"
os.environ["LLM_PROVIDERS"] = "mock"
os.environ["UPLOAD_DIR"] = f"{_tmp}/uploads"
os.environ["RATE_LIMIT_PER_MINUTE"] = "5"
os.environ["EMBEDDING_BACKEND"] = "hash"       # no 470 MB model download in tests
os.environ["RETRIEVAL_MIN_SCORE"] = "0.2"      # hash embeddings score lower than e5
os.environ["ANSWER_CACHE_MIN_SCORE"] = "0.97"
os.environ["ADMIN_API_KEY"] = "test-admin-key"
os.environ["ADMIN_PHONES"] = "+919800000001"
for _k in ("SUPABASE_URL", "SUPABASE_JWT_SECRET", "AUTH_REQUIRED", "GEMINI_API_KEY"):
    os.environ.pop(_k, None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.deps import ask_limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.services.llm import llm  # noqa: E402


if engine.dialect.name == "postgresql":
    from sqlalchemy import text

    with engine.begin() as _c:
        _c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    ask_limiter.reset()
    for p in llm.providers:
        if hasattr(p, "delay"):
            p.delay = 0
    yield


ADMIN = {"X-Admin-Key": "test-admin-key"}


@pytest.fixture
def admin():
    return ADMIN


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def farmer(client):
    r = client.post("/farmers", json={"name": "Murugan", "language": "ta", "district": "Coimbatore",
                                      "crops": ["Tomato", "Paddy"]})
    assert r.status_code == 201
    return r.json()
