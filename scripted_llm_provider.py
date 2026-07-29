"""
Dependency bundle passed to every graph node factory. Field-for-field
identical to ChatOrchestrationUseCase's constructor parameters (see
chat_orchestration_use_case.py) so the two orchestration strategies are
provably given the same capabilities - a difference in behavior between
them can only come from the orchestration logic itself, never from one
having access to something the other doesn't.
"""
from __future__ import annotations

from dataclasses import dataclass

from src.application.interfaces import (
    CachePort,
    IdGeneratorPort,
    LLMProviderFactory,
    VectorStorePort,
)
from src.application.use_cases.chat.tool_registry import ToolRegistry
from src.domain.repositories import (
    AgentRepository,
    AnalyticsRepository,
    ConversationRepository,
    TenantRepository,
)
from src.domain.services import PromptInjectionGuard, SystemPromptAssembler


@dataclass(frozen=True, slots=True)
class ChatGraphDeps:
    tenant_repo: TenantRepository
    agent_repo: AgentRepository
    conversation_repo: ConversationRepository
    analytics_repo: AnalyticsRepository
    llm_factory: LLMProviderFactory
    vector_store: VectorStorePort
    cache: CachePort
    id_generator: IdGeneratorPort
    prompt_assembler: SystemPromptAssembler
    injection_guard: PromptInjectionGuard
    tool_registry: ToolRegistry | None = None
