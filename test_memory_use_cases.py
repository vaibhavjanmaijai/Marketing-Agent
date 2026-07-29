"""
Shared test harness: builds a complete set of in-memory/fake adapters
wired together exactly as the real DI container will wire real adapters.
Each use-case test module imports `build_harness()` rather than
constructing fakes ad-hoc, so the wiring is tested consistently and stays
in sync with how production wiring will eventually look.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.application.use_cases.chat.tool_registry import ToolRegistry
from src.domain.services import PromptInjectionGuard, SystemPromptAssembler
from src.infrastructure.fakes import (
    FakeClock,
    FakeLLMProviderFactory,
    InMemoryEmailSender,
    InMemoryWhatsAppSender,
    SequentialIdGenerator,
)
from src.infrastructure.fakes.system_adapters import HmacTokenService, Pbkdf2PasswordHasher
from src.infrastructure.persistence.in_memory import (
    InMemoryAgentRepository,
    InMemoryAnalyticsRepository,
    InMemoryApiKeyRepository,
    InMemoryAuditLogRepository,
    InMemoryCache,
    InMemoryContentPieceRepository,
    InMemoryConversationRepository,
    InMemoryKnowledgeDocumentRepository,
    InMemoryLeadRepository,
    InMemoryMemoryRepository,
    InMemoryServiceBookingRepository,
    InMemoryTenantRepository,
    InMemoryUserRepository,
    InMemoryVectorStore,
    InMemoryVendorRepository,
    InMemoryWorkerRepository,
)


@dataclass
class TestHarness:
    tenant_repo: InMemoryTenantRepository
    user_repo: InMemoryUserRepository
    agent_repo: InMemoryAgentRepository
    conversation_repo: InMemoryConversationRepository
    memory_repo: InMemoryMemoryRepository
    lead_repo: InMemoryLeadRepository
    knowledge_repo: InMemoryKnowledgeDocumentRepository
    api_key_repo: InMemoryApiKeyRepository
    analytics_repo: InMemoryAnalyticsRepository
    audit_repo: InMemoryAuditLogRepository
    cache: InMemoryCache
    vector_store: InMemoryVectorStore
    llm_factory: FakeLLMProviderFactory
    email_sender: InMemoryEmailSender
    whatsapp_sender: InMemoryWhatsAppSender
    clock: FakeClock
    id_generator: SequentialIdGenerator
    password_hasher: Pbkdf2PasswordHasher
    token_service: HmacTokenService
    prompt_assembler: SystemPromptAssembler
    injection_guard: PromptInjectionGuard
    tool_registry: ToolRegistry
    # Phase 2
    worker_repo: InMemoryWorkerRepository
    vendor_repo: InMemoryVendorRepository
    content_repo: InMemoryContentPieceRepository
    booking_repo: InMemoryServiceBookingRepository


def build_harness(tools: list | None = None) -> TestHarness:
    return TestHarness(
        tenant_repo=InMemoryTenantRepository(),
        user_repo=InMemoryUserRepository(),
        agent_repo=InMemoryAgentRepository(),
        conversation_repo=InMemoryConversationRepository(),
        memory_repo=InMemoryMemoryRepository(),
        lead_repo=InMemoryLeadRepository(),
        knowledge_repo=InMemoryKnowledgeDocumentRepository(),
        api_key_repo=InMemoryApiKeyRepository(),
        analytics_repo=InMemoryAnalyticsRepository(),
        audit_repo=InMemoryAuditLogRepository(),
        cache=InMemoryCache(),
        vector_store=InMemoryVectorStore(),
        llm_factory=FakeLLMProviderFactory(),
        email_sender=InMemoryEmailSender(),
        whatsapp_sender=InMemoryWhatsAppSender(),
        clock=FakeClock(),
        id_generator=SequentialIdGenerator(),
        password_hasher=Pbkdf2PasswordHasher(),
        token_service=HmacTokenService(secret_key="test-secret-key-must-be-32-chars!!"),
        prompt_assembler=SystemPromptAssembler(),
        injection_guard=PromptInjectionGuard(),
        tool_registry=ToolRegistry(tools or []),
        # Phase 2
        worker_repo=InMemoryWorkerRepository(),
        vendor_repo=InMemoryVendorRepository(),
        content_repo=InMemoryContentPieceRepository(),
        booking_repo=InMemoryServiceBookingRepository(),
    )
