"""
Typed settings via pydantic-settings.

Configuration precedence:
1. Environment variables (PATHYDERM_ settings or aliases such as DATABASE_URL)
2. .env file
3. defaults declared here

Example:
    from pathyderm.config import get_settings
    settings = get_settings()
    db_url = settings.database_url
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Pathyderm application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------------
    # Environment
    # ------------------------------------------------------------------------
    env: Literal["dev", "test", "prod"] = Field(default="dev", alias="PATHYDERM_ENV")
    debug: bool = Field(default=False, alias="PATHYDERM_DEBUG")

    # ------------------------------------------------------------------------
    # Database
    # ------------------------------------------------------------------------
    database_url: str = Field(
        ...,
        alias="DATABASE_URL",
        description="PostgreSQL connection URL using the postgresql+psycopg driver",
    )
    db_pool_size: int = Field(default=10, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=20, alias="DB_MAX_OVERFLOW")
    db_echo: bool = Field(default=False, alias="DB_ECHO")

    # ------------------------------------------------------------------------
    # API
    # ------------------------------------------------------------------------
    api_host: str = Field(default="0.0.0.0", alias="API_HOST")
    api_port: int = Field(default=8000, alias="API_PORT")
    api_cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000"],
        alias="API_CORS_ORIGINS",
    )

    # ------------------------------------------------------------------------
    # Auth
    # ------------------------------------------------------------------------
    jwt_secret: str = Field(..., alias="JWT_SECRET")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_expire_hours: int = Field(default=24, alias="JWT_EXPIRE_HOURS")

    # ------------------------------------------------------------------------
    # LLM provider credentials
    # ------------------------------------------------------------------------
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    deepseek_api_key: str | None = Field(default=None, alias="DEEPSEEK_API_KEY")
    openrouter_api_key: str | None = Field(default=None, alias="OPENROUTER_API_KEY")
    custom_api_key: str | None = Field(default=None, alias="CUSTOM_API_KEY")
    custom_api_base: str | None = Field(default=None, alias="CUSTOM_API_BASE")

    # ------------------------------------------------------------------------
    # LLM audit
    # ------------------------------------------------------------------------
    audit_enabled: bool = Field(default=True, alias="PATHYDERM_AUDIT_ENABLED")
    audit_log_raw_prompts: bool = Field(
        default=False,
        alias="PATHYDERM_AUDIT_LOG_RAW_PROMPTS",
        description="Enable raw prompt logging for local development only.",
    )

    # ------------------------------------------------------------------------
    # Model defaults by role (override on DB user_settings/advanced_config)
    # Format: "provider:model" — ex: "openai:gpt-4o-mini"
    # ------------------------------------------------------------------------
    synthesis_model_default: str = Field(
        default="openai:gpt-4o-mini", alias="PATHYDERM_MODEL_SYNTHESIS"
    )
    rerank_judge_model_default: str = Field(
        default="openai:gpt-4o-mini", alias="PATHYDERM_MODEL_RERANK_JUDGE"
    )
    keyword_extraction_model_default: str = Field(
        default="openai:gpt-4o-mini", alias="PATHYDERM_MODEL_KEYWORD_EXTRACTION"
    )
    query_rewrite_model_default: str = Field(
        default="openai:gpt-4o-mini", alias="PATHYDERM_MODEL_QUERY_REWRITE"
    )
    agent_planner_model_default: str = Field(
        default="openai:gpt-4o", alias="PATHYDERM_MODEL_AGENT_PLANNER"
    )
    fact_extraction_model_default: str = Field(
        default="openai:gpt-4o-mini", alias="PATHYDERM_MODEL_FACT_EXTRACTION"
    )
    citation_validator_model_default: str = Field(
        default="openai:gpt-4o-mini", alias="PATHYDERM_MODEL_CITATION_VALIDATOR"
    )
    entity_resolution_model_default: str = Field(
        default="openai:gpt-4o-mini", alias="PATHYDERM_MODEL_ENTITY_RESOLUTION"
    )

    # ------------------------------------------------------------------------
    # Embedding
    # ------------------------------------------------------------------------
    embedding_model: str = Field(
        default="openai:text-embedding-3-small",
        alias="PATHYDERM_EMBEDDING_MODEL",
    )
    embedding_dim: int = Field(default=1536, alias="PATHYDERM_EMBEDDING_DIM")

    # ------------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------------
    default_chat_chunks: int = Field(default=10, alias="PATHYDERM_DEFAULT_CHAT_CHUNKS")
    rerank_pool_k: int = Field(default=30, alias="PATHYDERM_RERANK_POOL_K")
    bm25_enabled: bool = Field(default=True, alias="PATHYDERM_BM25_ENABLED")
    graph_search_enabled: bool = Field(default=True, alias="PATHYDERM_GRAPH_ENABLED")
    fact_triples_enabled: bool = Field(default=False, alias="PATHYDERM_FACT_TRIPLES_ENABLED")
    fact_triples_top_k: int = Field(default=20, alias="PATHYDERM_FACT_TRIPLES_TOP_K")

    # ------------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------------
    use_extractive_synthesis: bool = Field(
        default=True,
        alias="PATHYDERM_USE_EXTRACTIVE_SYNTHESIS",
        description="Enables the synthesis pipeline (formerly focused_qa_engine)",
    )

    # ------------------------------------------------------------------------
    # Concurrency
    # ------------------------------------------------------------------------
    llm_concurrency: int = Field(default=8, alias="PATHYDERM_LLM_CONCURRENCY")
    embedding_concurrency: int = Field(default=8, alias="PATHYDERM_EMBED_CONCURRENCY")

    # ------------------------------------------------------------------------
    # Validators
    # ------------------------------------------------------------------------
    @field_validator("audit_log_raw_prompts")
    @classmethod
    def warn_raw_prompts_in_prod(cls, v: bool, info) -> bool:
        if v and info.data.get("env") == "prod":
            raise ValueError(
                "audit_log_raw_prompts=True is forbidden in prod (leaks sensitive data)"
            )
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached singleton."""
    return Settings()  # type: ignore[call-arg]
