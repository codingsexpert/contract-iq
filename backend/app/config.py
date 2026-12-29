"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime configuration for ContractIQ."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ContractIQ"
    app_env: str = "development"
    allowed_origins: str = "http://localhost:3000"

    # Gemini API
    gemini_api_key: str = ""
    gemini_model_flash: str = "gemini-3-flash-preview"
    gemini_model_pro: str = "gemini-3.1-pro-preview"
    gemini_embedding_model: str = "gemini-embedding-001"
    rag_embedding_dim: int = 768

    # Supabase (used in Phase 3)
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    database_url: str = ""

    # Langfuse Observability (used in Phase 2/4)
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://us.cloud.langfuse.com"

    # Optional Integrations & Future AWS Migration
    stripe_secret_key: str = ""
    aws_region: str = ""
    s3_bucket: str = ""

    # Parser routing & guardrail thresholds
    min_chars_before_vision_fallback: int = 50
    max_empty_table_cell_ratio: float = 0.60
    max_pdf_size_mb: int = 10
    max_pdf_pages: int = 50
    analyze_rate_limit_per_min: int = 10
    parse_rate_limit_per_min: int = 30
    decision_rate_limit_per_min: int = 30
    rag_rate_limit_per_min: int = 25
    reindex_rate_limit_per_min: int = 5
    mcp_rate_limit_per_min: int = 30
    ai_rate_limit_per_min: int = 20
    finance_rate_limit_per_min: int = 60
    enable_pii_redaction: bool = True

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
