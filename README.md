# 🌱 Soils: farm advice in Tamil, Hindi and English

**Small farmers ask by text or voice and get short answers cited to the exact page of official crop guides.** They can also check a leaf photo for disease and get weather-based advice. Built for cheap phones and weak networks.

![Next.js](https://img.shields.io/badge/Next.js-PWA-000000?logo=nextdotjs)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)
![ONNX](https://img.shields.io/badge/ONNX-e5%20%2B%20MobileNetV3-005CED?logo=onnx&logoColor=white)
![Gemini](https://img.shields.io/badge/LLM-Gemini%20%E2%86%92%20Ollama-8E75B2)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

## 📱 See it in action

| Ask in Tamil, get cited answers | Crop Doctor | Weather advice |
|:---:|:---:|:---:|
| <img src="docs/screenshots/ask.png" width="260" alt="A Tamil question about tomato fruit borer with a cited answer"> | <img src="docs/screenshots/diagnose.png" width="260" alt="Tomato Septoria leaf spot detected at 98% confidence"> | <img src="docs/screenshots/weather.png" width="260" alt="3-day forecast with spraying advice"> |

## 📊 Results

| | |
|---|---|
| 🔎 **100%** | right crop guide in the top 4 results (96.8% ranked first), 94 questions in 3 languages |
| 🍃 **99.4%** | leaf-disease accuracy on a PlantVillage test split (38 classes, 17 MB model, ~7 ms on CPU) |
| 💬 **90.4%** | of answers cite a source (100-question set, Gemini 3.5 Flash-Lite) |
| 🚫 **100%** | of off-topic questions declined |
| ⚡ **~12 ms** | for a cached answer, down from 4–10 s |
| 🏋️ **0 failures** | across 1,200 questions with 50 users (mock LLM) |

<sub>Measured 5 Dec 2026 on a local Mac. PlantVillage photos have plain backgrounds, so accuracy on field photos will be lower.</sub>

## ✨ What it does

- **Ask by text or voice.** Answers stream in with numbered citations. Tap one to read the source passage, or have the answer read aloud.
- **Speaks the farmer's language.** Tamil and Hindi questions are searched as written *and* in English, and the best match wins.
- **Crop Doctor.** A leaf photo is compressed on the phone and classified (38 classes, 14 crops). Low-confidence results send the farmer to their local Krishi Vigyan Kendra (KVK).
- **Weather advice.** A 3-day forecast becomes spray, rain and heat guidance.
- **Works offline.** Installable PWA. Questions asked offline are sent later, without duplicates.

## 🏗️ Architecture

```mermaid
flowchart LR
    F["📱 Next.js PWA<br/>text · voice · photo"] --> A["⚙️ FastAPI"]
    A --> R["🔎 e5 embeddings<br/>pgvector HNSW"]
    R --> L["🤖 Gemini → Ollama → mock"]
    A --> C["🗃️ Answer cache"]
    A --> D["🍃 MobileNetV3 (ONNX)"]
    A --> W["🌦️ Open-Meteo"]
    P["📄 ICAR / NIPHM guides"] --> Q["🧵 Postgres job queue"] --> R
```

## 🧠 Engineering highlights

| Challenge | Solution |
|---|---|
| Grounded answers | RAG over ~220-word overlapping chunks, each fact cited with guide and page |
| LLM outages | Fallback chain with a circuit breaker and a safe fallback message |
| Slow, repeated questions | Semantic answer cache (cosine ≥ 0.97, same language), cleared when guides change |
| Background PDF ingestion | Postgres queue using `FOR UPDATE SKIP LOCKED`, retries with backoff |
| Access control | Supabase phone OTP, per-farmer ownership, protected admin routes |
| Quality | 35 backend tests (SQLite and Postgres in CI), 100-question evaluation, k6 load test |

**Stack:** Next.js (JavaScript + JSX) · FastAPI · PostgreSQL + pgvector · multilingual-e5 (ONNX) · Gemini / Ollama · MobileNetV3 (ONNX) · Supabase · Open-Meteo · Docker · GitHub Actions · k6

## 🛡️ Safety

The model is instructed to answer only from the supplied sources, say when it is unsure, never invent pesticide doses, and point farmers to their KVK or the Kisan Call Centre (1800-180-1551). Disease predictions are labelled as guesses. The evaluation flags any dose that doesn't appear in its sources.

---

## 🚀 Run it locally

**Needs:** Python 3.11+, Node 20+, Postgres 16+ with pgvector.

```bash
# 1. Database
docker compose up -d db

# 2. Backend (terminal 1)
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                          # add GEMINI_API_KEY and ADMIN_API_KEY
python -m app.migrate
python -m scripts.load_guides data/guides     # first run downloads e5 (~470 MB)
uvicorn app.main:app --reload                 # API docs: http://localhost:8000/docs

# 3. Worker (terminal 2)
cd backend && source .venv/bin/activate && python worker.py

# 4. Frontend (terminal 3)
cd frontend
npm install
cp .env.local.example .env.local              # Supabase URL + anon key for phone login
npm run dev                                   # http://localhost:3000
```

No Gemini key? Answers come from Ollama (`ollama pull qwen2.5:3b`) if it is running, otherwise from a built-in mock model.

<details>
<summary><b>Setup without Docker (Homebrew)</b></summary>

```bash
brew install postgresql@18 pgvector && brew services start postgresql@18
psql -d postgres -c "CREATE ROLE soils LOGIN PASSWORD 'soils';" -c "CREATE DATABASE soils OWNER soils;"
psql -d soils -c "CREATE EXTENSION vector;"
```

Homebrew's pgvector is built for Postgres 18+, not 17. For Ollama: `brew install ollama && brew services start ollama`.

In production, set `RUN_WORKER_IN_API=true` to skip the separate worker.

To test the offline queue, set the browser's Network panel to "Offline", ask a question, then go online. Voice input needs Chrome and microphone permission.
</details>

<details>
<summary><b>Crop guides and admin calls</b></summary>

PDFs live in `backend/data/guides/` (git-ignored), with display titles in `titles.json`. Indexed: NIPHM / ICAR-NCIPM IPM packages for tomato, chilli, rice, cotton, banana, groundnut, sugarcane and coconut (`https://niphm.gov.in/IPMPackages/<Crop>.pdf`).

The TNAU Crop Production Guides 2020 ([Agriculture](https://agritech.tnau.ac.in/pdf/AGRICULTURE.pdf), [Horticulture](https://agritech.tnau.ac.in/pdf/HORTICULTURE.pdf)) were unreachable at setup. Add them to `data/guides/` and rerun `load_guides` when the portal is up.

Send `X-Admin-Key: $ADMIN_API_KEY`:

| Call | What it does |
|---|---|
| `POST /admin/documents` (title + PDF) | Upload a guide; the worker indexes it |
| `GET /admin/documents`, `GET /admin/documents/{id}` | Status, pages, chunks, error |
| `POST /admin/documents/{id}/reindex`, `DELETE /admin/documents/{id}` | Rebuild or remove |
| `GET /admin/search?q=...` | Preview matched passages and English phrasings |
| `POST /admin/cache/clear` | Empty the answer cache |
| `GET /admin/metrics` | Usage, latency, models, cache, documents, jobs, feedback |
</details>

<details>
<summary><b>Train the leaf model</b></summary>

```bash
cd backend
python3.11 -m venv training/.venv
training/.venv/bin/pip install torch torchvision onnx onnxscript pillow
# PlantVillage colour images + leaf map from https://huggingface.co/datasets/mohanty/PlantVillage
#   -> data/plantvillage/raw/color/<class>/*.JPG and data/plantvillage/leaf-map.json
training/.venv/bin/python training/train_leaf.py --data data/plantvillage --epochs 5 --workers 2 --batch 32
```

Output: `backend/models/leaf_disease.onnx` and `leaf_disease.json` (git-ignored). Photos are split 80/10/10 **by leaf**, so test leaves are never seen in training. Results under 60% confidence send the farmer to their KVK.
</details>

<details>
<summary><b>Tests, evaluation and load testing</b></summary>

```bash
# Tests
cd backend && source .venv/bin/activate && pytest -q
TEST_DATABASE_URL=postgresql+psycopg://soils:soils@localhost:5432/soils_test pytest -q
cd ../frontend && npm run build

# Evaluation (from backend/)
python -m eval.run_eval              # search quality only, no LLM calls
python -m eval.run_eval --answers    # also checks citations, length, refusals, doses

# Load test
brew install k6
LLM_PROVIDERS=mock uvicorn app.main:app --port 8001 --workers 2    # from backend/
k6 run -e BASE_URL=http://localhost:8001 -e PROFILE=load loadtest/soils.js    # from repo root
```

`eval/questions.jsonl` has 74 English, 10 Tamil and 10 Hindi crop questions plus 6 off-topic ones. Results go to `eval/results/`. Load profiles: `smoke` (2 users), `load` (up to 50), `stress` (up to 150).

Known limit: "which mobile phone should I buy?" still matches a source weakly, though the model declines it.

In VS Code, `api.http` calls the API with the REST Client extension.
</details>

<details>
<summary><b>API reference</b></summary>

| Method | Path | What it does |
|---|---|---|
| POST | `/farmers` | Create a farmer profile |
| GET | `/farmers/me` | Logged-in user's profile |
| GET / PATCH | `/farmers/{id}` | Read or update a profile |
| GET | `/farmers/{id}/conversations` | List conversations |
| GET | `/conversations/{id}` | Conversation with messages |
| POST | `/ask` | Ask; streams `start`, `token`, `done` (with `sources`, `cache_hit`) |
| POST | `/diagnose` | Upload a leaf photo (optional `crop`) |
| GET | `/diagnose/crops` | Crops the model knows |
| GET | `/weather/advice?farmer_id=` | Forecast and farm advice |
| POST | `/feedback` | Rate an answer (1 or -1) |
| * | `/admin/...` | Guides, search preview, cache, metrics |

When login is on, send `Authorization: Bearer <Supabase access token>`.
</details>

<details>
<summary><b>Deploy (Supabase + Render + Vercel)</b></summary>

1. **Database:** create a Supabase project (Mumbai). Run `backend/db/migrations/001_init.sql` and `002_search_cache_auth.sql`, or set `AUTO_CREATE_TABLES=true`. Use the *Session pooler* string as `postgresql+psycopg://...`.
2. **Phone login:** enable Supabase's Phone provider and connect Twilio, MessageBird or Vonage (Indian numbers need DLT-registered templates). Note the project URL and anon key.
3. **Leaf model:** host `leaf_disease.onnx` and `leaf_disease.json` publicly and set `LEAF_MODEL_URL` to the `.onnx` link.
4. **API:** use the `render.yaml` blueprint or any Docker host. Set `DATABASE_URL`, `GEMINI_API_KEY`, `CORS_ORIGINS`, `SUPABASE_URL`, `ADMIN_API_KEY`, `ADMIN_PHONES`, `LEAF_MODEL_URL`, `AUTH_REQUIRED=true`, `RUN_WORKER_IN_API=true`. Allow 2 GB RAM (Render Standard), or use a free Hugging Face Docker Space.
5. **Guides:** `DATABASE_URL=<supabase url> python -m scripts.load_guides data/guides`, or upload via `POST /admin/documents`.
6. **Frontend:** import `frontend/` into Vercel. Set `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`.
</details>

<details>
<summary><b>Project layout</b></summary>

```
backend/
  app/
    main.py          FastAPI app and routers
    config.py        settings from .env
    migrate.py       applies db/migrations/*.sql once each
    models.py        SQLAlchemy tables
    schemas.py       request/response models
    deps.py          rate limit, auth, ownership and admin checks
    routers/         farmers, conversations, ask, diagnose, weather, feedback, admin
    services/        llm, prompts, embeddings, ingest, retrieval, answer_cache, language,
                     glossary, diagnosis, weather, jobs, rate_limit
  worker.py          PDF ingestion worker
  scripts/           load_guides, fetch_models
  training/          train_leaf.py
  eval/              questions.jsonl, run_eval.py
  db/migrations/     SQL schema
  tests/
frontend/
  app/               onboarding, chat, diagnose, weather
  components/        BottomNav, ChatMessage, OnlineStatus, Icon, RegisterSW
  lib/               api, auth, voice, offlineQueue, compressImage, i18n, farmer, useOnline
  public/            manifest, service worker, icons
loadtest/            k6 script
render.yaml
docker-compose.yml
```
</details>
