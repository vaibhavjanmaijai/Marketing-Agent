"""
Centralized settings, loaded from environment variables. This is the one
place secrets/connection strings are read from os.environ - everything
downstream receives them as constructor arguments, never reads env vars
itself, which is what keeps the application/domain layers free of any
notion of "environment" at all.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(key: str, default: str | None = None, *, required: bool = False) -> str:
    value = os.environ.get(key, default)
    if required and not value:
        raise RuntimeError(f"Required environment variable '{key}' is not set.")
    return value or ""


def _env_int(key: str, default: int) -> int:
    raw = os.environ.get(key)
    return int(raw) if raw else default


def _env_bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True, slots=True)
class Settings:
    environment: str = field(default_factory=lambda: _env("ENVIRONMENT", "development"))
    debug: bool = field(default_factory=lambda: _env_bool("DEBUG", False))

    database_url: str = field(default_factory=lambda: _env(
        "DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/ai_engine"
    ))
    db_pool_size: int = field(default_factory=lambda: _env_int("DB_POOL_SIZE", 10))
    db_max_overflow: int = field(default_factory=lambda: _env_int("DB_MAX_OVERFLOW", 20))

    redis_url: str = field(default_factory=lambda: _env("REDIS_URL", "redis://localhost:6379/0"))

    pinecone_api_key: str = field(default_factory=lambda: _env("PINECONE_API_KEY"))
    pinecone_index_name: str = field(default_factory=lambda: _env("PINECONE_INDEX_NAME", "ai-engine"))

    anthropic_api_key: str = field(default_factory=lambda: _env("ANTHROPIC_API_KEY"))
    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    google_api_key: str = field(default_factory=lambda: _env("GOOGLE_API_KEY"))

    jwt_secret_key: str = field(default_factory=lambda: _env("JWT_SECRET_KEY", required=True))

    cors_allowed_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        o.strip() for o in _env("CORS_ALLOWED_ORIGINS", "http://localhost:3000").split(",") if o.strip()
    ))

    rate_limit_requests_per_minute: int = field(
        default_factory=lambda: _env_int("RATE_LIMIT_REQUESTS_PER_MINUTE", 60)
    )

    aws_region: str = field(default_factory=lambda: _env("AWS_REGION", "ap-south-1"))
    ses_from_email: str = field(default_factory=lambda: _env("SES_FROM_EMAIL"))
    ses_configuration_set: str = field(default_factory=lambda: _env("SES_CONFIGURATION_SET"))

    whatsapp_phone_number_id: str = field(default_factory=lambda: _env("WHATSAPP_PHONE_NUMBER_ID"))
    whatsapp_access_token: str = field(default_factory=lambda: _env("WHATSAPP_ACCESS_TOKEN"))

    # "use_case" (default, ChatOrchestrationUseCase) or "langgraph"
    # (LangGraphChatOrchestrator) - see chat_router.py for where this is
    # read. Both implement the identical ChatRequestDTO -> ChatResponseDTO
    # contract; switching is a one-line config change, no code change.
    chat_orchestration_strategy: str = field(
        default_factory=lambda: _env("CHAT_ORCHESTRATION_STRATEGY", "use_case")
    )

    log_level: str = field(default_factory=lambda: _env("LOG_LEVEL", "INFO"))

    @staticmethod
    def for_testing() -> "Settings":
        """
        Constructs Settings without reading from os.environ or requiring
        JWT_SECRET_KEY to already be set - used by any test that needs a
        Settings instance (most don't; they use the in-memory fakes and
        harness directly) without polluting/depending on process
        environment state.
        """
        return Settings(
            environment="test",
            debug=True,
            database_url="postgresql+asyncpg://test:test@localhost:5432/test_db",
            jwt_secret_key="test-secret-key-must-be-32-characters-minimum",
        )
