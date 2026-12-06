"""Application settings loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed configuration for the AI2BI backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "test", "production"] = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    database_url: str = "postgresql+asyncpg://ai2bi_admin:dev_password@localhost:5433/ai2bi"
    analytics_database_url: str = (
        "postgresql+asyncpg://ai2bi_reader:reader_password@localhost:5433/ai2bi"
    )

    redis_url: str = "redis://localhost:6379/0"

    chroma_mode: Literal["http", "persistent"] = "http"
    chroma_host: str = "localhost"
    chroma_port: int = 8001
    chroma_persist_dir: str = "./chroma_data"
    chroma_collection_schema: str = "ai2bi_schema"
    chroma_collection_kpi: str = "ai2bi_kpis"

    # Free-cost hybrid LLM settings
    llm_provider: Literal["openai_compatible", "ollama"] = "openai_compatible"
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "openai/gpt-oss-120b"
    llm_timeout_seconds: float = 30.0

    ollama_enabled: bool = True
    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_model: str = "qwen2.5-coder:3b"

    embedding_provider: Literal["chromadb_default", "ollama"] = "chromadb_default"
    embedding_model: str = "all-MiniLM-L6-v2"

    # SQL execution safety limits
    sql_statement_timeout_ms: int = Field(default=5000, ge=500, le=30000)
    sql_max_rows: int = Field(default=500, ge=1, le=5000)
    sql_max_repair_attempts: int = Field(default=2, ge=0, le=5)
    sql_max_length: int = Field(default=10000, ge=200, le=50000)

    session_ttl_seconds: int = Field(default=86400, ge=60)
    query_cache_ttl_seconds: int = Field(default=900, ge=30)
    formatter_use_llm: bool = False
    log_level: str = "INFO"

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
