"""Phase 5-8: ingestion, search, answer cache, translation helpers, auth and admin protection."""
import json
import time

import jwt
import pytest

from app.config import settings
from app.db import SessionLocal
from app.models import Chunk, Document
from app.services import answer_cache
from app.services.glossary import keywords
from app.services.ingest import chunk_pages, extract_pages, PageText
from app.services.language import detect_script, glossary_query
from app.services.llm import LLMProvider, _Breaker, llm
from tests.pdf_util import make_pdf

TOMATO = ("Tomato whitefly Bemisia tabaci spreads tomato leaf curl virus. Install yellow sticky traps "
          "at 12 per acre, remove infected plants and keep the field free of weeds. ") * 4
PADDY = ("Paddy yellow stem borer causes dead heart and white ear. Install pheromone traps at 20 per "
         "hectare and clip the tips of seedlings before transplanting. ") * 4


def parse_sse(text: str) -> list[dict]:
    return [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]


def load_guide(client, admin, title, pages, tmp_path=None):
    import worker

    r = client.post("/admin/documents", data={"title": title},
                    files={"file": ("g.pdf", make_pdf(pages), "application/pdf")}, headers=admin)
    assert r.status_code == 202, r.text
    assert worker.run_once() is True
    return r.json()["id"]


# ---------- ingestion ----------

def test_extract_removes_headers_and_page_numbers(tmp_path):
    pages = [f"IPM PACKAGE FOR RICE {TOMATO if i % 2 else PADDY} 1{i}" for i in range(6)]
    # a repeated header line on its own and a bare page number on its own line
    pdf = make_pdf(pages)
    path = tmp_path / "g.pdf"
    path.write_bytes(pdf)
    out = extract_pages(path)
    assert len(out) == 6 and out[0].page == 1
    assert all(p.text for p in out)


def test_chunks_keep_page_numbers_and_overlap():
    words = " ".join(f"w{i}" for i in range(500))
    chunks = chunk_pages([PageText(3, words), PageText(4, "short page")], size=200, overlap=50)
    assert [c.page for c in chunks][:3] == [3, 3, 3]
    first, second = chunks[0].text.split(), chunks[1].text.split()
    assert len(first) == 200 and first[-50:] == second[:50]
    assert "short page" in chunks[-1].text  # a tiny page is not lost


def test_rejects_non_pdf_and_requires_admin(client, admin):
    r = client.post("/admin/documents", data={"title": "x"},
                    files={"file": ("x.pdf", b"hello", "application/pdf")}, headers=admin)
    assert r.status_code == 400
    assert client.get("/admin/documents").status_code == 403
    assert client.get("/admin/documents", headers={"X-Admin-Key": "wrong"}).status_code == 403


def test_failed_ingestion_marks_document_failed(client, admin):
    import worker

    r = client.post("/admin/documents", data={"title": "Broken"},
                    files={"file": ("b.pdf", b"%PDF-1.4 not really", "application/pdf")}, headers=admin)
    assert worker.run_once() is True
    doc = client.get(f"/admin/documents/{r.json()['id']}", headers=admin).json()
    assert doc["status"] == "failed" and doc["error"]


# ---------- search and answers ----------

def test_search_finds_the_right_guide_and_page(client, admin):
    load_guide(client, admin, "Tomato IPM", ["Introduction to the guide. " * 30, TOMATO])
    load_guide(client, admin, "Rice IPM", [PADDY])
    body = client.get("/admin/search", params={"q": "whitefly sticky traps tomato"}, headers=admin).json()
    top = body["sources"][0]
    assert top["title"] == "Tomato IPM" and top["page"] == 2 and "whitefly" in top["snippet"]


def test_keyword_match_lifts_the_passage_that_names_the_pest(monkeypatch):
    """Embeddings that prefer a general passage must not hide the one naming the pest."""
    from app.db import SessionLocal
    from app.models import Chunk, Document
    from app.services import retrieval

    def vec(x):
        return [x, (1 - x * x) ** 0.5] + [0.0] * 382

    monkeypatch.setattr(retrieval, "embed_query", lambda q: vec(1.0))
    with SessionLocal() as db:
        doc = Document(title="Cotton guide", file_path="x.pdf", status="ready")
        other = Document(title="Spraying safety", file_path="y.pdf", status="ready")
        db.add_all([doc, other])
        db.flush()
        for i in range(10):
            db.add(Chunk(document_id=other.id, page=i + 1, content=f"wear gloves near the sprayer {i}",
                         embedding=vec(0.95 - i * 0.001)))
        db.add(Chunk(document_id=doc.id, page=50, content="yellow sticky traps catch whiteflies and whitefly",
                     embedding=vec(0.85)))
        db.add(Chunk(document_id=doc.id, page=60, content="whitefly", embedding=vec(0.1)))
        db.commit()
        pages = [h["page"] for h in retrieval.search(db, ["whitefly in cotton"], k=3, min_score=0.5)]
        assert 50 in pages
        assert 60 not in pages  # a keyword match alone does not pass the minimum score
        doc.status = "failed"
        db.commit()
        pages = [h["page"] for h in retrieval.search(db, ["whitefly in cotton"], k=3, min_score=0.5)]
        assert pages == [1, 2, 3]  # the keyword index drops guides that are no longer ready


def test_ask_returns_sources(client, admin, farmer):
    load_guide(client, admin, "Rice IPM", [PADDY])
    events = parse_sse(client.post("/ask", json={"farmer_id": farmer["id"],
                                                 "question": "paddy stem borer pheromone traps"}).text)
    done = events[-1]
    assert done["sources"] and done["sources"][0]["title"] == "Rice IPM"
    conv = client.get(f"/conversations/{events[0]['conversation_id']}").json()
    assert conv["messages"][1]["sources"][0]["page"] == 1


def test_delete_document_removes_chunks(client, admin):
    doc_id = load_guide(client, admin, "Rice IPM", [PADDY])
    assert client.delete(f"/admin/documents/{doc_id}", headers=admin).status_code == 204
    with SessionLocal() as db:
        assert db.query(Chunk).count() == 0 and db.get(Document, doc_id) is None


# ---------- answer cache ----------

class FakeGemini(LLMProvider):
    name = "gemini"

    def __init__(self):
        self.calls = 0

    async def stream(self, system, prompt):
        self.calls += 1
        for word in "Use yellow sticky traps [1].".split(" "):
            yield word + " "


@pytest.fixture
def fake_gemini():
    saved = list(llm.providers)
    fake = FakeGemini()
    llm.providers[:] = [fake]
    llm.breakers["gemini"] = _Breaker()
    yield fake
    llm.providers[:] = saved


def test_answer_cache_reuses_first_question(client, farmer, fake_gemini):
    q = {"farmer_id": farmer["id"], "question": "How to control whitefly in tomato?"}
    first = parse_sse(client.post("/ask", json=q).text)[-1]
    second = parse_sse(client.post("/ask", json={**q, "question": "how to control whitefly in tomato"}).text)
    assert first["cache_hit"] is False and second[-1]["cache_hit"] is True
    assert fake_gemini.calls == 1
    assert "".join(e["text"] for e in second if e["type"] == "token").strip() == "Use yellow sticky traps [1]."


def test_answer_cache_skips_follow_ups_and_other_languages(client, farmer, fake_gemini):
    q = {"farmer_id": farmer["id"], "question": "How to control whitefly in tomato?"}
    start = parse_sse(client.post("/ask", json=q).text)
    # follow-up in the same conversation: never served from the cache
    follow = parse_sse(client.post("/ask", json={**q, "conversation_id": start[0]["conversation_id"]}).text)
    assert follow[-1]["cache_hit"] is False
    # same words, farmer reading Hindi: not served the English answer
    other = client.post("/farmers", json={"name": "Ram", "language": "hi"}).json()
    hi = parse_sse(client.post("/ask", json={**q, "farmer_id": other["id"]}).text)
    assert hi[-1]["cache_hit"] is False


def test_mock_answers_are_not_cached(client, farmer):
    q = {"farmer_id": farmer["id"], "question": "How to control whitefly in tomato?"}
    parse_sse(client.post("/ask", json=q).text)
    again = parse_sse(client.post("/ask", json=q).text)
    assert again[-1]["cache_hit"] is False


def test_new_guide_invalidates_cache(client, admin, farmer, fake_gemini):
    q = {"farmer_id": farmer["id"], "question": "How to control whitefly in tomato?"}
    parse_sse(client.post("/ask", json=q).text)
    time.sleep(0.01)
    load_guide(client, admin, "Tomato IPM", [TOMATO])
    again = parse_sse(client.post("/ask", json=q).text)
    assert again[-1]["cache_hit"] is False


# ---------- language ----------

def test_detect_script_and_glossary():
    assert detect_script("தக்காளியில் வெள்ளை ஈ") == "ta"
    assert detect_script("धान में तना छेदक") == "hi"
    assert detect_script("tomato leaf curl") == "en"
    assert keywords("தக்காளியில் வெள்ளை ஈ கட்டுப்படுத்துவது எப்படி?") == ["tomato", "whitefly", "control management"]
    assert keywords("धान में तना छेदक कीट") == ["paddy rice", "stem borer", "pest insect"]
    assert glossary_query("tomato whitefly") is None


def test_tamil_question_finds_english_guide(client, admin):
    load_guide(client, admin, "Tomato IPM", [TOMATO])
    load_guide(client, admin, "Rice IPM", [PADDY])
    body = client.get("/admin/search", params={"q": "தக்காளியில் வெள்ளை ஈ"}, headers=admin).json()
    assert body["searched_as"] == ["tomato whitefly"]
    assert body["sources"][0]["title"] == "Tomato IPM"


# ---------- auth ----------

SECRET = "test-jwt-secret-that-is-long-enough-for-hs256"


def token(sub="user-1", phone="919800000002", **extra):
    claims = {"sub": sub, "phone": phone, "aud": "authenticated", "exp": int(time.time()) + 600, **extra}
    return {"Authorization": "Bearer " + jwt.encode(claims, SECRET, algorithm="HS256")}


@pytest.fixture
def auth_on(monkeypatch):
    monkeypatch.setattr(settings, "supabase_jwt_secret", SECRET)
    yield


def test_logged_in_farmer_is_private(client, auth_on):
    me = client.post("/farmers", json={"name": "Murugan", "language": "ta"}, headers=token()).json()
    assert me["id"]
    assert client.get("/farmers/me", headers=token()).json()["id"] == me["id"]
    assert client.get(f"/farmers/{me['id']}", headers=token()).status_code == 200
    assert client.get(f"/farmers/{me['id']}", headers=token(sub="user-2")).status_code == 404
    assert client.get(f"/farmers/{me['id']}").status_code == 401
    r = client.post("/ask", json={"farmer_id": me["id"], "question": "hi"}, headers=token(sub="user-2"))
    assert r.status_code == 404


def test_signup_again_updates_same_profile(client, auth_on):
    a = client.post("/farmers", json={"name": "A", "language": "ta"}, headers=token())
    b = client.post("/farmers", json={"name": "B", "language": "hi"}, headers=token())
    assert a.status_code == 201 and b.status_code == 200 and a.json()["id"] == b.json()["id"]
    assert b.json()["name"] == "B"


def test_bad_or_expired_token_rejected(client, auth_on):
    assert client.get("/farmers/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    expired = token(exp=int(time.time()) - 10)
    assert client.get("/farmers/me", headers=expired).status_code == 401
    wrong_key = {"Authorization": "Bearer " + jwt.encode(
        {"sub": "x", "aud": "authenticated", "exp": int(time.time()) + 60}, "another-secret-of-enough-length-xx",
        algorithm="HS256")}
    assert client.get("/farmers/me", headers=wrong_key).status_code == 401


def test_auth_required_blocks_anonymous(client, auth_on, monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True)
    assert client.post("/farmers", json={"name": "X"}).status_code == 401
    assert client.get("/health").status_code == 200


def test_admin_by_phone(client, auth_on):
    assert client.get("/admin/metrics", headers=token(phone="919800000001")).status_code == 200
    assert client.get("/admin/metrics", headers=token(phone="919800000002")).status_code == 403


def test_unverified_phone_is_not_stored(client):
    r = client.post("/farmers", json={"name": "X", "phone": "+911234567890"})
    assert r.status_code == 201
    with SessionLocal() as db:
        from app.models import Farmer

        assert db.get(Farmer, r.json()["id"]).phone is None


def test_cache_entries_expire(client, farmer, fake_gemini, monkeypatch):
    q = {"farmer_id": farmer["id"], "question": "How to control whitefly in tomato?"}
    parse_sse(client.post("/ask", json=q).text)
    monkeypatch.setattr(settings, "answer_cache_ttl_hours", 0)
    with SessionLocal() as db:
        assert answer_cache.lookup(db, q["question"], "ta", "coimbatore") is None


def test_cache_is_per_district(client, farmer, fake_gemini):
    q = {"farmer_id": farmer["id"], "question": "How to control whitefly in tomato?"}
    parse_sse(client.post("/ask", json=q).text)
    other = client.post("/farmers", json={"name": "Kumar", "language": "ta", "district": "Madurai"}).json()
    again = parse_sse(client.post("/ask", json={**q, "farmer_id": other["id"]}).text)
    assert again[-1]["cache_hit"] is False
    same = client.post("/farmers", json={"name": "Selvi", "language": "ta", "district": " coimbatore "}).json()
    hit = parse_sse(client.post("/ask", json={**q, "farmer_id": same["id"]}).text)
    assert hit[-1]["cache_hit"] is True


class CutOffGemini(LLMProvider):
    name = "gemini"

    async def stream(self, system, prompt):
        from app.services.llm import AnswerCutOff

        yield "Use yellow "
        raise AnswerCutOff("gemini stopped early: MAX_TOKENS")


def test_cut_off_answer_is_marked_and_not_cached(client, farmer):
    saved = list(llm.providers)
    llm.providers[:] = [CutOffGemini()]
    llm.breakers["gemini"] = _Breaker()
    try:
        q = {"farmer_id": farmer["id"], "question": "How to control whitefly in tomato?"}
        events = parse_sse(client.post("/ask", json=q).text)
        text = "".join(e["text"] for e in events if e["type"] == "token")
        assert text.startswith("Use yellow") and "cut off" in text
        again = parse_sse(client.post("/ask", json=q).text)
        assert again[-1]["cache_hit"] is False
    finally:
        llm.providers[:] = saved
