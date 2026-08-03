from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlparse

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EmbeddingProviderType = Literal["fake", "local_http", "openai_compatible"]
LOCAL_APP_ENVS = {"local", "development", "test"}
LOCAL_HOSTS = {None, "localhost", "127.0.0.1", "0.0.0.0", "::1"}
PLACEHOLDER_SECRET = "change-me-before-use"
MIN_PRODUCTION_SECRET_LENGTH = 32
DEFAULT_DATABASE_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/sql_assistant"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "SQL Assistant"
    app_env: str = "local"
    source_revision: str | None = None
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
    # Internal platform DB connection pool. Total connections per process =
    # db_pool_size + db_max_overflow; size it against the managed Postgres
    # max_connections divided by the number of replicas.
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=20, ge=0)
    db_pool_timeout_seconds: int = Field(default=30, ge=1)
    db_pool_recycle_seconds: int = Field(default=1800, ge=1)
    # User-database engines are cached and pooled (per connection) so each query
    # reuses a connection instead of a fresh TCP+auth handshake. Kept small since
    # many distinct user databases may be cached at once.
    user_db_pool_size: int = Field(default=5, ge=1)
    user_db_max_overflow: int = Field(default=5, ge=0)
    user_db_pool_timeout_seconds: int = Field(default=30, ge=1)
    user_db_pool_recycle_seconds: int = Field(default=900, ge=1)
    user_db_engine_cache_size: int = Field(default=32, ge=1)
    # A hosted `sqlite` connection names a file on the API host, so without a
    # confinement root a workspace admin could point one at any server-readable
    # file. When set, every file-backed SQLite connection must resolve inside
    # this directory. Leave blank only in local/test environments: any other
    # APP_ENV rejects file-backed SQLite connections until it is configured.
    sqlite_data_directory: str | None = None
    jwt_secret_key: str = "change-me-before-use"
    fernet_key: str = "change-me-before-use"
    # Retired Fernet keys retained only so secrets encrypted under them can still
    # be decrypted during a key rotation. New secrets are always encrypted with
    # ``fernet_key`` (the primary). Re-encrypt at rest to fully drop an old key.
    additional_fernet_keys: list[str] = []
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 14
    email_verification_code_expire_minutes: int = 15
    email_verification_max_attempts: int = Field(default=5, ge=1)
    login_max_failed_attempts: int = Field(default=5, ge=1)
    login_lockout_minutes: int = Field(default=15, ge=1)
    # Refresh token is stored in an httpOnly cookie (not readable by JS). For a
    # cross-site frontend/API in production set this to "none" (the cookie is
    # then forced Secure). "lax" is correct for same-site and local development.
    refresh_token_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    email_from_address: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = True
    audit_log_retention_days: int = 180
    chat_history_retention_days: int = Field(default=90, ge=1)
    embedding_provider_type: EmbeddingProviderType | None = None
    embedding_api_key: str | None = None
    embedding_base_url: str | None = None
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = Field(default=1536, gt=0)
    query_memory_top_k: int = Field(default=5, gt=0)
    query_memory_min_similarity: float = Field(default=0.70, ge=0.0, le=1.0)
    query_memory_strong_similarity: float = Field(default=0.90, ge=0.0, le=1.0)
    chat_question_max_chars: int = Field(default=4000, gt=0, le=12000)
    # Per-user request rate on the LLM-backed chat endpoints (token bucket).
    # chat_rate_limit_requests <= 0 disables the limit. In-process only: each
    # replica enforces it independently (see rate_limit_service).
    chat_rate_limit_requests: int = Field(default=30, ge=0)
    chat_rate_limit_window_seconds: int = Field(default=60, ge=1)
    openai_compatible_json_mode_enabled: bool = False
    query_pipeline_timeout_seconds: float = Field(default=90.0, gt=0, le=300)
    # Local model servers (Ollama, LM Studio, llama.cpp) load the model on the
    # first request and generate far slower than a cloud API, so the cloud-tuned
    # pipeline/stage budgets routinely time out chat generation even though the
    # lightweight `GET /models` connection test passes instantly. For `local`
    # provider connections this single, generous budget replaces both the pipeline
    # budget and the SQL-generation / answer-synthesis stage caps; cloud providers
    # are unaffected. Raise it for large models on slow hardware.
    local_llm_timeout_seconds: float = Field(default=150.0, gt=0, le=600)
    sql_generation_max_tokens: int = Field(default=3000, gt=0, le=8000)
    sql_generation_timeout_seconds: float = Field(default=40.0, gt=0, le=180)
    sql_generation_include_routine_context: bool = False
    # When enabled, the SQL generator may return a single clarifying question
    # instead of SQL for a genuinely ambiguous request. A clarification is asked
    # at most once per thread (never on the turn after a clarification), and the
    # bar is high: the model prefers answering with a stated assumption whenever a
    # reasonable default exists. Off ⇒ the prompt never offers the option.
    clarification_enabled: bool = True
    query_execution_timeout_seconds: int = Field(default=15, ge=1, le=120)
    answer_synthesis_timeout_seconds: float = Field(default=35.0, gt=0, le=180)
    answer_synthesis_llm_enabled: bool = False
    answer_synthesis_reasoning_effort: str | None = None
    llm_request_seed: int | None = Field(default=7, ge=0)
    llm_request_top_p: float = Field(default=1.0, ge=0.0, le=1.0)
    # Connect timeout for LLM HTTP calls, kept short and separate from the
    # (long) read budget so a provider that won't even connect fails fast
    # instead of pinning a worker for the whole read timeout.
    llm_connect_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    # Custom provider endpoints are unrestricted in local/test environments. In
    # production, every custom hostname must be explicitly allowlisted so a
    # workspace owner cannot turn the API into an internal-network proxy.
    llm_provider_allowed_hosts: list[str] = []
    # Private/loopback custom provider targets are disabled in production unless
    # the operator explicitly opts in (for example, to reach an internal Ollama).
    llm_provider_allow_private_networks: bool = False
    # Transient LLM transport failures (ConnectError, connect timeout, 5xx, 429)
    # are retried with exponential backoff so a brief provider/network blip does
    # not surface as a failed answer. 0 disables retries. Read timeouts (a slow
    # model) are NOT retried so the pipeline budget is not multiplied.
    llm_request_max_retries: int = Field(default=2, ge=0, le=5)
    llm_retry_backoff_seconds: float = Field(default=0.4, ge=0, le=10)
    schema_context_selector_llm_enabled: bool = False
    schema_context_selector_max_tokens: int = Field(default=300, gt=0)
    schema_context_selector_timeout_seconds: float = Field(default=15.0, gt=0, le=120)
    # During schema discovery, sample a few example values for low-cardinality
    # columns so the model knows real domains (a flag is 0/1, not 'yes'). Turn off
    # for databases where even categorical column values must not reach the model.
    schema_value_sampling_enabled: bool = True
    llm_judge_enabled: bool = False
    llm_judge_max_result_rows: int = Field(default=10, ge=0)
    llm_judge_max_tokens: int = Field(default=700, gt=0)
    llm_judge_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    visualization_planner_enabled: bool = False
    visualization_planner_llm_enabled: bool = True
    visualization_planner_max_result_rows: int = Field(default=5, ge=0)
    visualization_planner_max_tokens: int = Field(default=1200, gt=0)
    visualization_planner_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    # Follow-up question suggestions are a small, low-cost advisory stage (unlike
    # the other optional LLM stages above) so they default to enabled.
    followup_suggestions_llm_enabled: bool = True
    followup_suggestions_max_tokens: int = Field(default=300, gt=0)
    followup_suggestions_timeout_seconds: float = Field(default=20.0, gt=0, le=120)

    @model_validator(mode="after")
    def require_non_default_secrets_outside_development(self) -> Self:
        """Reject unsafe runtime settings outside local development and tests."""

        if self.app_env.lower() in LOCAL_APP_ENVS:
            return self
        _validate_production_secret("JWT_SECRET_KEY", self.jwt_secret_key)
        _validate_production_secret("FERNET_KEY", self.fernet_key)
        for index, extra_key in enumerate(self.additional_fernet_keys):
            _validate_production_secret(f"ADDITIONAL_FERNET_KEYS[{index}]", extra_key)
        if self.reload:
            raise ValueError("RELOAD must be disabled outside local/test environments.")
        if self.enable_docs:
            raise ValueError("ENABLE_DOCS must be disabled outside local/test environments.")
        frontend_host = urlparse(self.frontend_base_url).hostname
        if frontend_host in LOCAL_HOSTS:
            raise ValueError(
                "FRONTEND_BASE_URL must use a non-localhost URL outside local/test environments."
            )
        _validate_production_database_url(self.database_url)
        _validate_production_cors(self.cors_allowed_origins, self.cors_allowed_origin_regex)
        return self

    def is_allowed_request_origin(self, origin: str) -> bool:
        """Return whether a browser ``Origin`` header is a trusted frontend.

        Mirrors the CORS allow-list (exact origins plus the optional regex) so
        state-changing cookie endpoints can reject cross-site requests.
        """

        candidate = origin.strip()
        if not candidate:
            return False
        if candidate in self.cors_allowed_origins:
            return True
        regex = self.cors_allowed_origin_regex
        return bool(regex and re.fullmatch(regex, candidate))


def _validate_production_secret(name: str, value: str) -> None:
    """Reject placeholder, blank, or weak production secrets."""

    stripped_value = value.strip()
    if not stripped_value or stripped_value == PLACEHOLDER_SECRET:
        raise ValueError(
            "JWT_SECRET_KEY and FERNET_KEY must be configured outside local/test environments."
        )
    if len(stripped_value) < MIN_PRODUCTION_SECRET_LENGTH:
        raise ValueError(
            f"{name} must be at least {MIN_PRODUCTION_SECRET_LENGTH} characters "
            "outside local/test environments."
        )


def _validate_production_cors(origins: list[str], origin_regex: str | None) -> None:
    """Reject localhost/wildcard CORS configuration outside local/test envs.

    The shipped defaults allow credentialed access from any ``http://localhost``
    origin and the regex only matches ``http://`` hosts, so without this check a
    production deploy that forgets to set CORS would both trust localhost and
    reject its own HTTPS frontend.
    """

    configured = False
    for origin in origins:
        stripped = origin.strip()
        if stripped == "*":
            raise ValueError(
                "CORS_ALLOWED_ORIGINS must not be a wildcard with credentialed "
                "requests outside local/test environments."
            )
        if urlparse(stripped).hostname in LOCAL_HOSTS:
            raise ValueError(
                "CORS_ALLOWED_ORIGINS must not include localhost origins "
                "outside local/test environments."
            )
        configured = True
    if origin_regex and origin_regex.strip():
        if "localhost" in origin_regex or "127.0.0.1" in origin_regex:
            raise ValueError(
                "CORS_ALLOWED_ORIGIN_REGEX must not target localhost "
                "outside local/test environments."
            )
        configured = True
    if not configured:
        raise ValueError(
            "CORS_ALLOWED_ORIGINS or CORS_ALLOWED_ORIGIN_REGEX must be configured "
            "outside local/test environments."
        )


def _validate_production_database_url(database_url: str) -> None:
    """Reject default or local internal database URLs outside local/test envs."""

    stripped_url = database_url.strip()
    if not stripped_url or stripped_url == DEFAULT_DATABASE_URL:
        raise ValueError("DATABASE_URL must be configured outside local/test environments.")
    database_host = urlparse(stripped_url).hostname
    if database_host in LOCAL_HOSTS:
        raise ValueError(
            "DATABASE_URL must use a non-localhost database outside local/test environments."
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
