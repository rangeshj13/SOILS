-- KisanMitra schema. Runs automatically in docker compose, and in the Supabase SQL editor.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS farmers (
    id          VARCHAR(36) PRIMARY KEY,
    name        VARCHAR(100) NOT NULL,
    phone       VARCHAR(20) UNIQUE,
    language    VARCHAR(5)  NOT NULL DEFAULT 'en',
    district    VARCHAR(100),
    lat         DOUBLE PRECISION,
    lon         DOUBLE PRECISION,
    crops       JSON        NOT NULL DEFAULT '[]',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS conversations (
    id          VARCHAR(36) PRIMARY KEY,
    farmer_id   VARCHAR(36) NOT NULL REFERENCES farmers(id) ON DELETE CASCADE,
    title       VARCHAR(120) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_conversations_farmer ON conversations(farmer_id, created_at DESC);

CREATE TABLE IF NOT EXISTS messages (
    id              VARCHAR(36) PRIMARY KEY,
    conversation_id VARCHAR(36) NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            VARCHAR(10) NOT NULL CHECK (role IN ('user', 'assistant')),
    content         TEXT NOT NULL,
    client_id       VARCHAR(64) UNIQUE,
    reply_to        VARCHAR(36),
    sources         JSON NOT NULL DEFAULT '[]',
    model           VARCHAR(60),
    latency_ms      INTEGER,
    first_token_ms  INTEGER,
    cache_hit       BOOLEAN NOT NULL DEFAULT false,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_messages_conversation ON messages(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS ix_messages_reply_to ON messages(reply_to);

CREATE TABLE IF NOT EXISTS diagnoses (
    id          VARCHAR(36) PRIMARY KEY,
    farmer_id   VARCHAR(36) NOT NULL REFERENCES farmers(id) ON DELETE CASCADE,
    image_path  VARCHAR(255) NOT NULL,
    crop        VARCHAR(50),
    label       VARCHAR(100) NOT NULL,
    confidence  DOUBLE PRECISION NOT NULL,
    top_k       JSON NOT NULL DEFAULT '[]',
    model       VARCHAR(60) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS feedback (
    id          VARCHAR(36) PRIMARY KEY,
    message_id  VARCHAR(36) NOT NULL UNIQUE REFERENCES messages(id) ON DELETE CASCADE,
    rating      INTEGER NOT NULL CHECK (rating IN (1, -1)),
    comment     TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS documents (
    id           VARCHAR(36) PRIMARY KEY,
    title        VARCHAR(200) NOT NULL,
    file_path    VARCHAR(255) NOT NULL,
    status       VARCHAR(20) NOT NULL DEFAULT 'queued',
    chunk_count  INTEGER NOT NULL DEFAULT 0,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Filled by the ingestion worker in phase 5. 384 = all-MiniLM / multilingual-e5-small size.
CREATE TABLE IF NOT EXISTS chunks (
    id           BIGSERIAL PRIMARY KEY,
    document_id  VARCHAR(36) NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page         INTEGER,
    content      TEXT NOT NULL,
    embedding    vector(384)
);
CREATE INDEX IF NOT EXISTS ix_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS jobs (
    id            VARCHAR(36) PRIMARY KEY,
    type          VARCHAR(50) NOT NULL,
    payload       JSON NOT NULL DEFAULT '{}',
    status        VARCHAR(20) NOT NULL DEFAULT 'queued',
    attempts      INTEGER NOT NULL DEFAULT 0,
    max_attempts  INTEGER NOT NULL DEFAULT 3,
    last_error    TEXT,
    run_after     TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_jobs_due ON jobs(status, run_after);
