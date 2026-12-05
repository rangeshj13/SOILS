-- Phase 5-8: crop-guide search, answer cache, phone login. Safe to run more than once.
CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE farmers   ADD COLUMN IF NOT EXISTS auth_user_id VARCHAR(64) UNIQUE;

ALTER TABLE documents ADD COLUMN IF NOT EXISTS page_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS error      TEXT;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now();

CREATE INDEX IF NOT EXISTS ix_chunks_document ON chunks(document_id);

CREATE TABLE IF NOT EXISTS answer_cache (
    id          VARCHAR(36) PRIMARY KEY,
    language    VARCHAR(5)  NOT NULL,
    question    TEXT        NOT NULL,
    embedding   vector(384) NOT NULL,
    answer      TEXT        NOT NULL,
    sources     JSON        NOT NULL DEFAULT '[]',
    model       VARCHAR(60),
    hits        INTEGER     NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_answer_cache_lang_created ON answer_cache(language, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_answer_cache_embedding ON answer_cache USING hnsw (embedding vector_cosine_ops);
