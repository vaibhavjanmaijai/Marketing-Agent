"""
Composition root: the one place real infrastructure adapters
(SqlAlchemy*, RedisCache, PineconeVectorStore, Production LLM factory) are
constructed and wired into use cases. Every use case constructor takes
only ports/interfaces as parameters (see src/application/use_cases/*) -
this module is what supplies the concrete implementations at runtime, the
same role build_harness() in tests/unit/harness.py plays for the
in-memory fakes in tests.

FastAPI route handlers depend on functions here via Depends(), not on
this module's internals directly, so swapping any adapter (e.g.
PineconeVectorStore for a different vector DB later) only ever requires
changing this file.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.interfaces import (
    CachePort,
    EmailSenderPort,
    LLMProviderFactory,
    VectorStorePort,
    WhatsAppSenderPort,
)
from src.domain.services import PromptInjectionGuard, SystemPromptAssembler
from src.infrastructure.config.settings import Settings
from src.infrastructure.fakes.system_adapters import HmacTokenService, Pbkdf2PasswordHasher, SystemClock
from src.infrastructure.llm.providers import ProductionLLMProviderFactory
from src.infrastructure.persistence.postgres.repositories import (
    SqlAlchemyAgentRepository,
    SqlAlchemyAnalyticsRepository,
    SqlAlchemyApiKeyRepository,
    SqlAlchemyAuditLogRepository,
    SqlAlchemyConversationRepository,
    SqlAlchemyKnowledgeDocumentRepository,
    SqlAlchemyLeadRepository,
    SqlAlchemyMemoryRepository,
    SqlAlchemyTenantRepository,
    SqlAlchemyUserRepository,
)
from src.infrastructure.persistence.postgres.session import build_engine, build_session_factory


@lru_cache
def get_settings() -> Settings:
    """Cached so env vars are parsed exactly once per process, not once
    per request - settings are immutable for the process lifetime."""
    return Settings()


@lru_cache
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    settings = get_settings()
    engine = build_engine(
        settings.database_url,
        echo=settings.debug,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )
    return build_session_factory(engine)


@lru_cache
def get_llm_provider_factory() -> LLMProviderFactory:
    settings = get_settings()
    return ProductionLLMProviderFactory(
        anthropic_api_key=settings.anthropic_api_key or None,
        openai_api_key=settings.openai_api_key or None,
        google_api_key=settings.google_api_key or None,
    )


@lru_cache
def get_cache() -> CachePort:
    from src.infrastructure.persistence.redis import RedisCache

    settings = get_settings()
    return RedisCache.from_url(settings.redis_url)


@lru_cache
def get_vector_store() -> VectorStorePort:
    from src.infrastructure.persistence.pinecone import PineconeVectorStore

    settings = get_settings()
    return PineconeVectorStore.from_api_key(settings.pinecone_api_key, settings.pinecone_index_name)


@lru_cache
def get_password_hasher() -> Pbkdf2PasswordHasher:
    return Pbkdf2PasswordHasher()


@lru_cache
def get_token_service() -> HmacTokenService:
    return HmacTokenService(secret_key=get_settings().jwt_secret_key)


@lru_cache
def get_clock() -> SystemClock:
    return SystemClock()


@lru_cache
def get_id_generator():
    from src.infrastructure.fakes.system_adapters import UuidGenerator

    # UuidGenerator lives under infrastructure/fakes/ alongside the
    # test-oriented FakeClock/SequentialIdGenerator, but it is itself a
    # real, unconditional `str(uuid.uuid4())` implementation with no
    # test-only behavior - it's grouped there because IdGeneratorPort's
    # whole reason to exist is testability (SequentialIdGenerator is what
    # tests actually inject), and UuidGenerator is simply the production
    # implementation of that same port, kept next to its test sibling.
    return UuidGenerator()


@lru_cache
def get_prompt_assembler() -> SystemPromptAssembler:
    return SystemPromptAssembler()


@lru_cache
def get_injection_guard() -> PromptInjectionGuard:
    return PromptInjectionGuard()


@lru_cache
def get_email_sender() -> EmailSenderPort:
    """
    Returns a real AWS SES-backed sender (SesEmailSender). Raises a clear
    config error rather than silently constructing a sender that will
    fail on every send if SES_FROM_EMAIL isn't set - failing at startup/
    first-use is much easier to diagnose than discovering it only when a
    lead follow-up silently never arrives.
    """
    settings = get_settings()
    if not settings.ses_from_email:
        raise RuntimeError(
            "SES_FROM_EMAIL is not configured. Set it to a verified SES sender address "
            "to enable POST /email."
        )
    from src.infrastructure.messaging.email.ses_email_sender import SesEmailSender

    return SesEmailSender(
        region_name=settings.aws_region,
        from_email=settings.ses_from_email,
        configuration_set=settings.ses_configuration_set or None,
    )


@lru_cache
def get_whatsapp_sender() -> WhatsAppSenderPort:
    """
    Returns a real Meta WhatsApp Cloud API sender (MetaWhatsAppSender).
    Same fail-fast rationale as get_email_sender(): a missing
    WHATSAPP_ACCESS_TOKEN should surface immediately, not as a silent
    no-op the first time a follow-up needs to go out.
    """
    settings = get_settings()
    if not settings.whatsapp_phone_number_id or not settings.whatsapp_access_token:
        raise RuntimeError(
            "WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_ACCESS_TOKEN must both be set "
            "to enable POST /whatsapp."
        )
    from src.infrastructure.messaging.whatsapp.meta_whatsapp_sender import MetaWhatsAppSender

    return MetaWhatsAppSender(
        phone_number_id=settings.whatsapp_phone_number_id,
        access_token=settings.whatsapp_access_token,
    )


@dataclass
class RequestScopedRepositories:
    """
    Bundles every repository constructed against ONE shared AsyncSession
    for the duration of a single request - this is what
    SqlAlchemyUnitOfWork's docstring describes: every repository here
    writes through the same transaction, so a use case that touches
    several of them (e.g. ChatOrchestrationUseCase appending a message
    AND recording an analytics event) either commits everything together
    or rolls back everything together.
    """

    session: AsyncSession
    tenant_repo: SqlAlchemyTenantRepository
    user_repo: SqlAlchemyUserRepository
    agent_repo: SqlAlchemyAgentRepository
    conversation_repo: SqlAlchemyConversationRepository
    memory_repo: SqlAlchemyMemoryRepository
    lead_repo: SqlAlchemyLeadRepository
    knowledge_repo: SqlAlchemyKnowledgeDocumentRepository
    api_key_repo: SqlAlchemyApiKeyRepository
    analytics_repo: SqlAlchemyAnalyticsRepository
    audit_repo: SqlAlchemyAuditLogRepository

    @staticmethod
    def build(session: AsyncSession) -> "RequestScopedRepositories":
        return RequestScopedRepositories(
            session=session,
            tenant_repo=SqlAlchemyTenantRepository(session),
            user_repo=SqlAlchemyUserRepository(session),
            agent_repo=SqlAlchemyAgentRepository(session),
            conversation_repo=SqlAlchemyConversationRepository(session),
            memory_repo=SqlAlchemyMemoryRepository(session),
            lead_repo=SqlAlchemyLeadRepository(session),
            knowledge_repo=SqlAlchemyKnowledgeDocumentRepository(session),
            api_key_repo=SqlAlchemyApiKeyRepository(session),
            analytics_repo=SqlAlchemyAnalyticsRepository(session),
            audit_repo=SqlAlchemyAuditLogRepository(session),
        )


def build_chat_orchestrator(repos: RequestScopedRepositories, tool_registry):
    """
    Selects between ChatOrchestrationUseCase (default) and
    LangGraphChatOrchestrator based on Settings.chat_orchestration_strategy
    - the one place in the codebase that branches on which orchestration
    strategy to use, mirroring how ProductionLLMProviderFactory is the
    one place that branches on LLM provider. Both implementations take
    identical constructor arguments and expose the identical
    `execute(ChatRequestDTO) -> ChatResponseDTO` contract, so chat_router.py
    never needs to know which one it got.
    """
    settings = get_settings()
    common_kwargs = dict(
        tenant_repo=repos.tenant_repo,
        agent_repo=repos.agent_repo,
        conversation_repo=repos.conversation_repo,
        analytics_repo=repos.analytics_repo,
        llm_factory=get_llm_provider_factory(),
        vector_store=get_vector_store(),
        cache=get_cache(),
        id_generator=get_id_generator(),
        prompt_assembler=get_prompt_assembler(),
        injection_guard=get_injection_guard(),
        tool_registry=tool_registry,
    )

    if settings.chat_orchestration_strategy == "langgraph":
        from src.infrastructure.llm.orchestration.graphs.chat_graph import LangGraphChatOrchestrator
        from src.infrastructure.llm.orchestration.graphs.chat_graph_deps import ChatGraphDeps

        return LangGraphChatOrchestrator(ChatGraphDeps(**common_kwargs))

    from src.application.use_cases.chat.chat_orchestration_use_case import ChatOrchestrationUseCase

    return ChatOrchestrationUseCase(**common_kwargs)
