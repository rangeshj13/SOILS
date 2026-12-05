# Soils

Farm advice for small farmers, in Tamil, Hindi and English. Farmers ask questions by text or
voice and get short answers from ICAR/NIPHM and TNAU crop guides with page citations, check a
leaf photo for disease, and get weather-based farm advice. Built to work on cheap phones and
weak networks.

**Stack:** Next.js (JavaScript + JSX, PWA) · FastAPI · PostgreSQL + pgvector · multilingual-e5
embeddings (ONNX) · Gemini with a local Ollama fallback · MobileNetV3 leaf model (ONNX) ·
Supabase phone login · Open-Meteo · Docker · GitHub Actions · k6

## Features

| Area | How it works |
|---|---|
| Onboarding, language (en / ta / hi), crops, location | Profile kept on the phone; optional SMS login |
| Ask (text or voice) | Streamed answers (SSE) from the crop guides, each fact cited as [1], [2] with guide + page; tap a source to read the passage; answers can be read aloud |
| Crop-guide search | PDFs → cleaned page text → ~220-word overlapping chunks → `intfloat/multilingual-e5-small` vectors → pgvector HNSW search |
| Tamil / Hindi questions | Searched as written **and** in English (LLM translation + a built-in farm glossary), best score wins |
| Answer cache | A near-identical first question (cosine ≥ 0.97, same language) reuses the answer; cleared when guides change |
| LLM chain | Gemini → Ollama (qwen2.5:3b) → mock, with a circuit breaker and a safe fallback message |
| Crop Doctor | Photo compressed on the phone, MobileNetV3 trained on PlantVillage (38 classes, 14 crops), limited to the farmer's crop; says so when a crop isn't covered |
| Weather | 3-day Open-Meteo forecast, 1-hour cache, spray / rain / heat advice, offline copy |
| Offline | Questions asked offline send themselves later, no duplicates (`client_id`); installable PWA |
| Jobs | Postgres job queue (`FOR UPDATE SKIP LOCKED`, retries with backoff) for PDF ingestion |
| Login | Supabase phone OTP; each farmer profile belongs to one login; `/admin` needs an admin key or admin phone |
| Quality | 35 backend tests (SQLite and Postgres in CI), 100-question evaluation set, k6 load test |

## Measured results (5 Dec 2026, local Mac)

| What | Result |
|---|---|
| Search, 94 farming questions (en/ta/hi) | right guide in top 4: **100%**; ranked first: **96.8%**; expected topic in sources: **96.8%** |
| Answers (Gemini 3.5 Flash-Lite), 100 questions | cite a source: **90.4%**; ≤160 words: **100%**; off-topic declined: **100%**; no dose missing from sources: **100%** |
| Tamil / Hindi answers | cite a source: **100% / 90%**; right guide first: **100% / 100%** |
| Leaf model (38 classes, leaf-grouped test split) | **99.4%** accuracy, 17 MB ONNX, ~7 ms per photo on CPU |
| Load test, 50 users, mock LLM | 1,200 questions, **0 failures**; search + database adds ~20-40 ms per question |
| Cached answer | ~12 ms instead of 4-10 s |

One off-topic question ("which mobile phone should I buy?") still gets a weakly matching source;
the model declines it anyway.

## Run it locally

You need Python 3.11+, Node 20+ and Postgres 16+ with pgvector (Docker, or Homebrew on a Mac).

### 1. Database

With Docker:

```bash
docker compose up -d db
```

Or with Homebrew (no Docker), which is how the dev Mac is set up:

```bash
brew install postgresql@18 pgvector && brew services start postgresql@18
psql -d postgres -c "CREATE ROLE soils LOGIN PASSWORD 'soils';" -c "CREATE DATABASE soils OWNER soils;"
psql -d soils -c "CREATE EXTENSION vector;"
```

(Homebrew's pgvector is built for Postgres 18+, not 17.)

### 2. Backend (terminal 1)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # add GEMINI_API_KEY; set ADMIN_API_KEY to any long random string
python -m app.migrate         # creates the tables (also runs on API start)
python -m scripts.load_guides data/guides     # index the crop-guide PDFs (first run downloads e5, ~470 MB)
uvicorn app.main:app --reload
```

API docs: http://localhost:8000/docs

Without a Gemini key, answers come from Ollama if it is running
(`brew install ollama && brew services start ollama && ollama pull qwen2.5:3b`),
otherwise from the built-in mock model, so the app always works.

### 3. Worker (terminal 2)

Processes PDFs uploaded through `POST /admin/documents`:

```bash
cd backend && source .venv/bin/activate && python worker.py
```

(In production you can set `RUN_WORKER_IN_API=true` instead and skip the separate worker.)

### 4. Frontend (terminal 3)

```bash
cd frontend
npm install
cp .env.local.example .env.local   # add the Supabase URL + anon key to turn on phone login
npm run dev
```

Open http://localhost:3000. For a phone-sized view, use your browser's device toolbar.
To test the offline queue, switch the Network panel to "Offline", ask a question, then go online.
Voice input needs Chrome (desktop or Android) and microphone permission.

### Crop guides

`backend/data/guides/` holds the PDFs (git-ignored) and `titles.json` (display titles).
Currently indexed: the NIPHM / ICAR-NCIPM AESA-based IPM packages for tomato, chilli, rice,
cotton, banana, groundnut, sugarcane and coconut (`https://niphm.gov.in/IPMPackages/<Crop>.pdf`).
The TNAU Crop Production Guides 2020 (`https://agritech.tnau.ac.in/pdf/AGRICULTURE.pdf` and
`HORTICULTURE.pdf`) were not reachable when this was set up; download them when the TNAU portal
is up, put them in `data/guides/` and run `python -m scripts.load_guides data/guides` again.

Useful admin calls (send `X-Admin-Key: $ADMIN_API_KEY`):

| Call | What it does |
|---|---|
| `POST /admin/documents` (title + PDF) | Upload a guide; the worker indexes it |
| `GET /admin/documents`, `GET /admin/documents/{id}` | Status, pages, chunks, error |
| `POST /admin/documents/{id}/reindex`, `DELETE /admin/documents/{id}` | Rebuild or remove |
| `GET /admin/search?q=...` | See which passages a question finds (and its English search phrasings) |
| `POST /admin/cache/clear` | Empty the answer cache |
| `GET /admin/metrics` | Usage, latency, models, cache, documents, jobs, feedback |

### Leaf-disease model

`backend/models/leaf_disease.onnx` + `leaf_disease.json` (git-ignored). To train it again:

```bash
cd backend
python3.11 -m venv training/.venv
training/.venv/bin/pip install torch torchvision onnx onnxscript pillow
# PlantVillage colour images + leaf map from https://huggingface.co/datasets/mohanty/PlantVillage
#   -> data/plantvillage/raw/color/<class>/*.JPG and data/plantvillage/leaf-map.json
training/.venv/bin/python training/train_leaf.py --data data/plantvillage --epochs 5 --workers 2 --batch 32
```

Photos are split 80/10/10 by leaf (not by photo), so test leaves are never seen in training.
PlantVillage photos are taken on plain backgrounds, so real field photos score lower than the
test accuracy suggests. Results under 60% confidence send the farmer to their KVK.

### Evaluation (100 questions)

```bash
cd backend && source .venv/bin/activate
python -m eval.run_eval            # search quality only (fast, no LLM calls)
python -m eval.run_eval --answers  # also generates answers and checks citations, length, refusals, doses
```

`eval/questions.jsonl`: 74 English, 10 Tamil and 10 Hindi questions across the 8 indexed crops,
plus 6 off-topic questions that should be declined. Results go to `eval/results/`.

### Load test

```bash
brew install k6
# start a backend that uses the mock model so you measure the app, not Gemini quota:
LLM_PROVIDERS=mock uvicorn app.main:app --port 8001 --workers 2   # from backend/
k6 run -e BASE_URL=http://localhost:8001 -e PROFILE=load loadtest/soils.js
```

Profiles: `smoke` (2 users), `load` (ramp to 50 users), `stress` (ramp to 150).

### Tests

```bash
cd backend && source .venv/bin/activate && pytest -q          # SQLite, no model downloads
TEST_DATABASE_URL=postgresql+psycopg://soils:soils@localhost:5432/soils_test pytest -q
cd frontend && npm run build
```

In VS Code, install the recommended extensions when prompted; `api.http` lets you call the API
with the REST Client extension.

## Project layout

```
backend/
  app/
    main.py            FastAPI app and routers
    config.py          settings from .env
    migrate.py         applies db/migrations/*.sql once each
    models.py          SQLAlchemy tables (pgvector on Postgres, JSON on SQLite)
    schemas.py         request/response models
    deps.py            rate limit, Supabase JWT auth, ownership and admin checks
    routers/           farmers, conversations, ask (SSE), diagnose, weather, feedback, admin
    services/          llm, prompts, embeddings, ingest, retrieval, answer_cache, language,
                       glossary, diagnosis, weather, jobs, rate_limit
  worker.py            background job worker (PDF ingestion)
  scripts/             load_guides (bulk index PDFs), fetch_models (download leaf model on deploy)
  training/            train_leaf.py (PlantVillage -> ONNX)
  eval/                questions.jsonl, run_eval.py
  db/migrations/       SQL schema (also used on Supabase)
  tests/
frontend/
  app/                 pages: onboarding + phone login, chat, diagnose, weather
  components/          BottomNav, ChatMessage, OnlineStatus, Icon, RegisterSW
  lib/                 api, auth (Supabase), voice, offlineQueue, compressImage, i18n, farmer, useOnline
  public/              manifest, service worker, icons
loadtest/              k6 script
render.yaml            Render blueprint for the API
docker-compose.yml
```

## API

| Method | Path | What it does |
|---|---|---|
| POST | `/farmers` | Create a farmer profile (linked to the login when logged in) |
| GET | `/farmers/me` | The logged-in user's profile |
| GET / PATCH | `/farmers/{id}` | Read or update a profile |
| GET | `/farmers/{id}/conversations` | List conversations |
| GET | `/conversations/{id}` | Conversation with messages |
| POST | `/ask` | Ask a question; streams `start`, `token`, `done` (with `sources`, `cache_hit`) |
| POST | `/diagnose` | Upload a leaf photo (multipart, optional `crop`) |
| GET | `/diagnose/crops` | Crops the leaf model knows |
| GET | `/weather/advice?farmer_id=` | Forecast + farm advice |
| POST | `/feedback` | Rate an answer (1 or -1) |
| * | `/admin/...` | Guides, search preview, cache, metrics (admin only) |

When login is on, send `Authorization: Bearer <Supabase access token>`; farmers created by a
login can only be used with that login.

## Deploy

1. **Database: Supabase.** Create a project (region Mumbai), then run `backend/db/migrations/001_init.sql`
   and `002_search_cache_auth.sql` in the SQL editor (or let the API run them with
   `AUTO_CREATE_TABLES=true`). Use the *Session pooler* connection string as
   `postgresql+psycopg://...`.
2. **Phone login: Supabase Auth.** Enable the Phone provider and connect an SMS provider
   (Twilio, MessageBird or Vonage; Indian numbers need DLT-registered templates). Note the
   project URL and anon key.
3. **Leaf model.** Upload `backend/models/leaf_disease.onnx` and `leaf_disease.json` somewhere
   public (for example a Hugging Face model repo) and set `LEAF_MODEL_URL` to the `.onnx` link.
4. **API: Render** (`render.yaml` blueprint) or any Docker host. Set `DATABASE_URL`,
   `GEMINI_API_KEY`, `CORS_ORIGINS` (your Vercel URL), `SUPABASE_URL`, `ADMIN_API_KEY`,
   `ADMIN_PHONES`, `LEAF_MODEL_URL`, `AUTH_REQUIRED=true`, `RUN_WORKER_IN_API=true`.
   The embedding model needs about 1 GB of RAM: use a 2 GB instance (Render Standard), or a
   free Hugging Face Docker Space.
5. **Load the guides** into the production database: run
   `DATABASE_URL=<supabase url> python -m scripts.load_guides data/guides` from your machine,
   or upload them through `POST /admin/documents`.
6. **Frontend: Vercel.** Import `frontend/`, set `NEXT_PUBLIC_API_URL`,
   `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY`.

## Safety

Answers come only from the supplied sources; the model must say when it is unsure, never invent
pesticide doses, cite the source of each fact, and point farmers to their KVK or the Kisan Call
Centre (1800-180-1551). Disease predictions are labelled as guesses, limited to crops the model
knows, and low-confidence results send the farmer to a KVK. The evaluation's `--answers` mode
flags any dose in an answer that does not appear in its sources.
