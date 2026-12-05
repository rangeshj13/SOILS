-- Cached answers are reused only within the same language and district
-- (answers can mention the district's conditions).
ALTER TABLE answer_cache ADD COLUMN IF NOT EXISTS scope VARCHAR(120) NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS ix_answer_cache_scope ON answer_cache(language, scope, created_at DESC);
