"""App settings, loaded from environment variables or a .env file."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://kisan:kisan@localhost:5432/kisanmitra"
    auto_create_tables: bool = True  # dev convenience; use db/migrations in production

    cors_origins: str = "http://localhost:3000"

    # LLM providers, tried in this order. Unknown or unconfigured ones are skipped.
    llm_providers: str = "gemini,ollama,mock"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_thinking_budget: int | None = 0          # Gemini 2.x
    gemini_thinking_level: str | None = "minimal"   # Gemini 3.x: minimal | low | medium | high
    # Thinking tokens count against this limit on Gemini 3, so keep it well above the answer size.
    gemini_max_output_tokens: int = 2048
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    llm_timeout_seconds: float = 30.0
    breaker_failures: int = 3          # failures before a provider is skipped
    breaker_cooldown_seconds: int = 60  # how long it is skipped

    # Crop-guide search. "e5" = intfloat/multilingual-e5-small (384-d, en/ta/hi);
    # "hash" = tiny deterministic stand-in used by tests (no model download).
    embedding_backend: str = "e5"
    retrieval_k: int = 4
    retrieval_min_score: float = 0.81  # cosine similarity; below this a chunk is not used
    chunk_words: int = 220
    chunk_overlap_words: int = 40
    translate_queries: bool = True     # ta/hi questions are also searched in English

    # Answer cache: a near-identical first question in the same language reuses the answer.
    answer_cache_enabled: bool = True
    answer_cache_min_score: float = 0.97
    answer_cache_ttl_hours: int = 24 * 7

    # Auth (Supabase phone login). Off locally until SUPABASE_URL or SUPABASE_JWT_SECRET is set.
    supabase_url: str | None = None        # https://<ref>.supabase.co  (JWKS, new projects)
    supabase_jwt_secret: str | None = None  # legacy HS256 secret
    auth_required: bool = False
    admin_api_key: str | None = None        # X-Admin-Key header for /admin
    admin_phones: str = ""                  # comma-separated, e.g. +919876543210

    # Deploy helpers
    run_worker_in_api: bool = False     # one container: process jobs in a thread of the API
    leaf_model_url: str | None = None   # download models/leaf_disease.onnx (+ .json) at startup
    warm_up_on_start: bool = True       # load the embedding model at startup, not on the first question

    rate_limit_per_minute: int = 20
    upload_dir: str = "uploads"
    max_upload_mb: int = 8
    max_pdf_mb: int = 60
    weather_cache_seconds: int = 3600

    # Default location when a farmer has not shared one (Coimbatore)
    default_lat: float = 11.0168
    default_lon: float = 76.9558

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def provider_list(self) -> list[str]:
        return [p.strip().lower() for p in self.llm_providers.split(",") if p.strip()]

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def auth_enabled(self) -> bool:
        return bool(self.supabase_url or self.supabase_jwt_secret)

    @property
    def admin_phone_list(self) -> list[str]:
        return [p.strip() for p in self.admin_phones.split(",") if p.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
