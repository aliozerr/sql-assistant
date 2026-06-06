from __future__ import annotations

from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlparse

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EmbeddingProviderType = Literal["fake", "local_http", "openai_compatible"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "SQL Assistant"
    app_env: str = "local"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    reload: bool = True
    enable_docs: bool = True
    frontend_base_url: str = "http://127.0.0.1:5173"
    cors_allowed_origins: list[str] = [
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ]
    cors_allowed_origin_regex: str | None = r"^http://(127\.0\.0\.1|localhost):\d+$"

    database_url: str = Field(
        default="postgresql+psycopg://postgres:postgres@localhost:5432/sql_assistant"
    )
    jwt_secret_key: str = "change-me-before-use"
    fernet_key: str = "change-me-before-use"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 14
    email_verification_code_expire_minutes: int = 15
    email_from_address: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = True
    audit_log_retention_days: int = 180
    embedding_provider_type: EmbeddingProviderType | None = None
    embedding_api_key: str | None = None
    embedding_base_url: str | None = None
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = Field(default=1536, gt=0)
    query_memory_top_k: int = Field(default=5, gt=0)
    query_memory_min_similarity: float = Field(default=0.70, ge=0.0, le=1.0)
    query_memory_strong_similarity: float = Field(default=0.90, ge=0.0, le=1.0)
    llm_judge_enabled: bool = False
    llm_judge_max_result_rows: int = Field(default=10, ge=0)
    llm_judge_max_tokens: int = Field(default=700, gt=0)
    visualization_planner_enabled: bool = False
    visualization_planner_llm_enabled: bool = False
    visualization_planner_max_result_rows: int = Field(default=5, ge=0)
    visualization_planner_max_tokens: int = Field(default=300, gt=0)
    visualization_planner_timeout_seconds: float = Field(default=5.0, gt=0, le=30)

    @model_validator(mode="after")
    def require_non_default_secrets_outside_development(self) -> Self:
        """Reject unsafe runtime settings outside local development and tests."""

        if self.app_env.lower() in {"local", "development", "test"}:
            return self
        placeholder = "change-me-before-use"
        if self.jwt_secret_key == placeholder or self.fernet_key == placeholder:
            raise ValueError(
                "JWT_SECRET_KEY and FERNET_KEY must be configured outside local/test environments."
            )
        if self.reload:
            raise ValueError("RELOAD must be disabled outside local/test environments.")
        if self.enable_docs:
            raise ValueError("ENABLE_DOCS must be disabled outside local/test environments.")
        frontend_host = urlparse(self.frontend_base_url).hostname
        if frontend_host in {None, "localhost", "127.0.0.1", "0.0.0.0", "::1"}:
            raise ValueError(
                "FRONTEND_BASE_URL must use a non-localhost URL outside local/test environments."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
