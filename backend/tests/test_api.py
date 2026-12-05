import io
import json

from PIL import Image

from app.services.llm import AllProvidersFailed, FallbackLLM, LLMProvider, MockProvider
from app.services.weather import advice_for


def parse_sse(text: str) -> list[dict]:
    return [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_create_and_read_farmer(client, farmer):
    r = client.get(f"/farmers/{farmer['id']}")
    assert r.status_code == 200
    assert r.json()["crops"] == ["tomato", "paddy"]
    assert client.get("/farmers/nope").status_code == 404


def test_update_farmer(client, farmer):
    r = client.patch(f"/farmers/{farmer['id']}", json={"lat": 11.0, "lon": 77.0})
    assert r.json()["lat"] == 11.0


def test_ask_streams_and_saves(client, farmer):
    r = client.post("/ask", json={"farmer_id": farmer["id"], "question": "Why are tomato leaves curling?"})
    assert r.status_code == 200
    events = parse_sse(r.text)
    assert events[0]["type"] == "start"
    assert any(e["type"] == "token" for e in events)
    done = events[-1]
    assert done["type"] == "done" and done["model"] == "mock"

    conv = client.get(f"/conversations/{events[0]['conversation_id']}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"]
    convs = client.get(f"/farmers/{farmer['id']}/conversations").json()
    assert len(convs) == 1


def test_ask_continues_conversation(client, farmer):
    first = parse_sse(client.post("/ask", json={"farmer_id": farmer["id"], "question": "Q1"}).text)
    conv_id = first[0]["conversation_id"]
    client.post("/ask", json={"farmer_id": farmer["id"], "question": "Q2", "conversation_id": conv_id})
    conv = client.get(f"/conversations/{conv_id}").json()
    assert len(conv["messages"]) == 4


def test_resend_with_same_client_id_returns_saved_answer(client, farmer):
    body = {"farmer_id": farmer["id"], "question": "Leaf spots?", "client_id": "abc-123"}
    first = parse_sse(client.post("/ask", json=body).text)
    second = parse_sse(client.post("/ask", json=body).text)
    assert second[0].get("replayed") is True
    assert second[-1]["message_id"] == first[-1]["message_id"]
    conv = client.get(f"/conversations/{first[0]['conversation_id']}").json()
    assert len(conv["messages"]) == 2  # no duplicate question or answer


def test_rate_limit(client, farmer):
    codes = [client.post("/ask", json={"farmer_id": farmer["id"], "question": f"q{i}"}).status_code
             for i in range(6)]
    assert codes[:5] == [200] * 5 and codes[5] == 429


def test_feedback(client, farmer, admin):
    done = parse_sse(client.post("/ask", json={"farmer_id": farmer["id"], "question": "Q"}).text)[-1]
    assert client.post("/feedback", json={"message_id": done["message_id"], "rating": 1}).status_code == 204
    assert client.post("/feedback", json={"message_id": done["message_id"], "rating": -1}).status_code == 204
    m = client.get("/admin/metrics", headers=admin).json()
    assert m["answers"] == 1 and m["feedback_positive_rate"] == 0.0


def _jpeg(size=(1600, 1200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (60, 140, 60)).save(buf, "JPEG")
    return buf.getvalue()


def test_diagnose(client, farmer):
    r = client.post("/diagnose", data={"farmer_id": farmer["id"], "crop": "tomato"},
                    files={"image": ("leaf.jpg", _jpeg(), "image/jpeg")})
    assert r.status_code == 200
    body = r.json()
    assert body["label"] and 0 <= body["confidence"] <= 1 and len(body["top_k"]) == 3


def test_diagnose_rejects_non_image(client, farmer):
    r = client.post("/diagnose", data={"farmer_id": farmer["id"]},
                    files={"image": ("x.jpg", b"not an image", "image/jpeg")})
    assert r.status_code == 400


def test_document_upload_creates_job_and_worker_runs_it(client, admin):
    from tests.pdf_util import make_pdf

    pdf = make_pdf(["Tomato whitefly control: use yellow sticky traps at 12 per acre and remove weeds. " * 5])
    r = client.post("/admin/documents", data={"title": "TNAU Tomato guide"},
                    files={"file": ("tomato.pdf", pdf, "application/pdf")}, headers=admin)
    assert r.status_code == 202
    import worker
    assert worker.run_once() is True
    assert worker.run_once() is False
    docs = client.get("/admin/documents", headers=admin).json()
    assert docs[0]["status"] == "ready" and docs[0]["chunk_count"] >= 1


def test_weather_rules():
    rainy = [{"date": "d1", "temp_max": 30, "temp_min": 22, "rain_mm": 0, "wind_max_kmh": 8},
             {"date": "d2", "temp_max": 29, "temp_min": 21, "rain_mm": 12, "wind_max_kmh": 10}]
    kinds = [a["kind"] for a in advice_for(rainy)]
    assert "rain" in kinds

    hot_windy = [{"date": "d1", "temp_max": 38, "temp_min": 26, "rain_mm": 0, "wind_max_kmh": 22}]
    kinds = [a["kind"] for a in advice_for(hot_windy)]
    assert "wind" in kinds and "heat" in kinds


class _Broken(LLMProvider):
    name = "broken"

    async def stream(self, system, prompt):
        raise RuntimeError("down")
        yield ""


async def _collect(llm):
    return [x async for x in llm.stream("s", "p")]


def test_fallback_to_next_provider():
    import asyncio
    out = asyncio.run(_collect(FallbackLLM([_Broken(), MockProvider(delay=0)])))
    assert out and all(name == "mock" for name, _ in out)


def test_all_providers_failed():
    import asyncio
    import pytest
    with pytest.raises(AllProvidersFailed):
        asyncio.run(_collect(FallbackLLM([_Broken()])))


def test_circuit_breaker_skips_failing_provider():
    import asyncio
    calls = {"n": 0}

    class Counting(_Broken):
        async def stream(self, system, prompt):
            calls["n"] += 1
            raise RuntimeError("down")
            yield ""

    llm = FallbackLLM([Counting(), MockProvider(delay=0)])
    for _ in range(6):
        asyncio.run(_collect(llm))
    assert calls["n"] == 3  # skipped after 3 failures (breaker_failures default)


def test_diagnose_unsupported_crop_with_model(client, farmer):
    from app.services import diagnosis as dx

    if dx.get_model() is None:
        import pytest

        pytest.skip("leaf model not installed")
    r = client.post("/diagnose", data={"farmer_id": farmer["id"], "crop": "paddy"},
                    files={"image": ("leaf.jpg", _jpeg(), "image/jpeg")})
    body = r.json()
    assert r.status_code == 200 and body["top_k"] == [] and "KVK" in body["advice"]
    r = client.post("/diagnose", data={"farmer_id": farmer["id"], "crop": "tomato"},
                    files={"image": ("leaf.jpg", _jpeg(), "image/jpeg")})
    assert all(k["label"].startswith("Tomato") for k in r.json()["top_k"])
