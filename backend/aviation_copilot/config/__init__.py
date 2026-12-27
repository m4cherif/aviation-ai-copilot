"""Application settings, read from environment variables and an optional .env file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]

ProviderName = Literal["none", "openai", "anthropic", "openai_compatible"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_ignore_empty=True, extra="ignore"
    )

    # LLM provider. "none" selects the offline analytical mode.
    llm_provider: ProviderName = "none"
    llm_model: str | None = None
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    llm_base_url: str | None = None
    llm_timeout_seconds: float = Field(60, gt=0, le=600)
    llm_max_retries: int = Field(1, ge=0, le=5)
    llm_max_output_tokens: int = Field(16_000, ge=256, le=64_000)
    llm_effort: Literal["low", "medium", "high"] | None = None

    # Execution limits
    max_question_chars: int = Field(2_000, ge=50, le=20_000)
    max_tool_calls: int = Field(6, ge=1, le=20)
    max_llm_calls: int = Field(8, ge=1, le=30)
    max_graph_steps: int = Field(50, ge=15, le=200)
    max_execution_seconds: float = Field(120, gt=0, le=900)
    max_repair_attempts: int = Field(1, ge=0, le=3)

    # Data layer
    data_dir: Path = PROJECT_ROOT / "data"
    duckdb_threads: int = Field(2, ge=1, le=16)
    query_timeout_seconds: float = Field(15, gt=0, le=120)
    max_result_rows: int = Field(200, ge=10, le=1_000)

    # Retrieval
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_threads: int = Field(2, ge=1, le=16)
    retrieval_top_k: int = Field(5, ge=1, le=10)
    retrieval_min_similarity: float = Field(0.35, ge=0, le=1)

    # Optimization integration
    optimization_export_dir: Path | None = None
    optimization_api_url: str | None = None
    optimization_time_limit_seconds: float = Field(20, gt=0, le=60)

    # API
    api_host: str = "127.0.0.1"
    api_port: int = Field(8000, ge=1, le=65535)
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    allowed_hosts: str = "localhost,127.0.0.1"
    max_request_bytes: int = Field(64_000, ge=1_000)
    max_concurrent_chats: int = Field(2, ge=1, le=16)
    enable_ingestion: bool = True
    max_upload_bytes: int = Field(5_000_000, ge=1_000)
    max_user_documents: int = Field(50, ge=0)

    # Sessions
    max_sessions: int = Field(200, ge=1)
    session_ttl_seconds: float = Field(7_200, gt=0)

    @model_validator(mode="after")
    def _provider_is_configured(self) -> Settings:
        if self.llm_provider == "none":
            return self
        if not self.llm_model:
            raise ValueError("LLM_MODEL is required when LLM_PROVIDER is set")
        if self.llm_provider == "openai" and not self.openai_api_key:
            raise ValueError("OPENAI_API_KEY is required for LLM_PROVIDER=openai")
        if self.llm_provider == "anthropic" and not self.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required for LLM_PROVIDER=anthropic")
        if self.llm_provider == "openai_compatible" and not self.llm_base_url:
            raise ValueError("LLM_BASE_URL is required for LLM_PROVIDER=openai_compatible")
        return self

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
