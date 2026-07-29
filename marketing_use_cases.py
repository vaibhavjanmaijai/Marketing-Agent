from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from src.application.dto.chat_dto import ChatRequestDTO, ChatResponseDTO
from src.application.interfaces import (
    CachePort,
    ChatRole,
    ChatTurn,
    IdGeneratorPort,
    LLMProviderError,
    LLMProviderFactory,
    LLMRequest,
    VectorStorePort,
)
from src.application.use_cases.chat.tool_registry import (
    ToolExecutionContext,
    ToolRegistry,
)
from src.domain.entities import (
    Agent,
    AgentStatus,
    AnalyticsEvent,
    AnalyticsEventType,
    Conversation,
    ConversationStatus,
    Message,
    MessageRole,
    Tenant,
)
from src.domain.exceptions import (
    EntityNotFoundError,
    InvariantViolationError,
    PromptInjectionDetectedError,
    QuotaExceededError,
)
from src.domain.repositories import (
    AgentRepository,
    AnalyticsRepository,
    ConversationRepository,
    TenantRepository,
)
from src.domain.services import PromptInjectionGuard, SystemPromptAssembler
from src.domain.value_objects import AgentId, ConversationId, TenantId

logger = logging.getLogger(__name__)

_CONVERSATION_MEMORY_WINDOW = 20  # messages of short-term recall sent to the LLM
_MAX_TOOL_CALL_ROUNDS = 4  # hard cap to prevent runaway tool-call loops
_RAG_TOP_K = 4
_RAG_SCORE_THRESHOLD = 0.15


class ChatOrchestrationUseCase:
    """
    Orchestrates one end-user chat turn end-to-end:

      1. Validate tenant is operational and agent is active (fail fast,
         clear error - never silently serve a paused/archived agent).
      2. Enforce monthly conversation quota from the tenant's billing plan.
      3. Find-or-create the conversation for this end-user+agent.
      4. Scan the inbound message for prompt-injection attempts.
      5. Retrieve relevant knowledge (RAG) via the vector store.
      6. Assemble the system prompt (personality + domain + retrieved context).
      7. Call the LLM via the tenant/agent's configured provider, with a
         single automatic fallback to the agent's fallback_model_config if
         the primary provider call fails.
      8. Run the tool-call loop if the model requests tool use (bounded).
      9. Persist the user + assistant messages, emit analytics events.

    This use case depends only on ports/interfaces (repositories, the LLM
    factory, the vector store, cache, clock, id generator) - it has zero
    imports from infrastructure, so the exact same code runs unchanged
    whether it's backed by the in-memory fakes (today) or Postgres/Redis/
    Pinecone/real LLM SDKs (once those adapters are written).
    """

    def __init__(
        self,
        tenant_repo: TenantRepository,
        agent_repo: AgentRepository,
        conversation_repo: ConversationRepository,
        analytics_repo: AnalyticsRepository,
        llm_factory: LLMProviderFactory,
        vector_store: VectorStorePort,
        cache: CachePort,
        id_generator: IdGeneratorPort,
        prompt_assembler: SystemPromptAssembler,
        injection_guard: PromptInjectionGuard,
        tool_registry: ToolRegistry | None = None,
    ) -> None:
        self._tenants = tenant_repo
        self._agents = agent_repo
        self._conversations = conversation_repo
        self._analytics = analytics_repo
        self._llm_factory = llm_factory
        self._vector_store = vector_store
        self._cache = cache
        self._ids = id_generator
        self._prompt_assembler = prompt_assembler
        self._injection_guard = injection_guard
        self._tool_registry = tool_registry

    async def execute(self, request: ChatRequestDTO) -> ChatResponseDTO:
        tenant_id = TenantId(request.tenant_id)

        tenant = await self._require_operational_tenant(tenant_id)
        agent = await self._require_active_agent(tenant_id, request.agent_slug)

        await self._enforce_conversation_quota(tenant)

        conversation = await self._get_or_create_conversation(
            tenant_id, agent.id, request.channel, request.external_user_identifier, request.conversation_id
        )

        scan = self._injection_guard.scan(request.message)
        if scan.is_suspicious:
            logger.warning(
                "Prompt injection attempt blocked: tenant=%s agent=%s patterns=%s",
                tenant_id, agent.id, scan.matched_patterns,
            )
            await self._analytics.record(
                AnalyticsEvent.create(
                    tenant_id,
                    AnalyticsEventType.ERROR_OCCURRED,
                    agent_id=agent.id,
                    conversation_id=conversation.id.value,
                    properties={"reason": "prompt_injection_blocked", "patterns": list(scan.matched_patterns)},
                )
            )
            raise PromptInjectionDetectedError(
                "Your message could not be processed. Please rephrase your question."
            )

        user_message = Message(
            id=self._ids.new_id(),
            conversation_id=conversation.id,
            role=MessageRole.USER,
            content=request.message,
            created_at=datetime.now(timezone.utc),
        )
        await self._conversations.append_message(tenant_id, user_message)
        conversation.append_message(user_message)

        retrieved_context, used_rag = await self._retrieve_context(tenant_id, agent, request.message)
        system_prompt = self._prompt_assembler.assemble(agent, retrieved_context)

        history_turns = self._build_history_turns(conversation)

        completion, used_fallback = await self._complete_with_fallback(
            agent, system_prompt, history_turns
        )

        tool_calls_made: list[str] = []
        escalated = False
        rounds = 0
        while completion.requested_tool_use and rounds < _MAX_TOOL_CALL_ROUNDS:
            rounds += 1
            tool_turns: list[ChatTurn] = []
            for call in completion.tool_calls:
                tool_calls_made.append(call.tool_name)
                if self._tool_registry is None or not self._tool_registry.has_tool(call.tool_name):
                    tool_result_text = f"Tool '{call.tool_name}' is not available."
                else:
                    ctx = ToolExecutionContext(
                        tenant_id=tenant_id,
                        agent_id=agent.id,
                        external_user_identifier=request.external_user_identifier,
                        conversation_id=conversation.id.value,
                    )
                    result = await self._tool_registry.execute(call.tool_name, ctx, call.tool_input)
                    tool_result_text = result.result_content
                    if call.tool_name == "escalate_to_human" and result.success:
                        escalated = True
                tool_turns.append(
                    ChatTurn(
                        role=ChatRole.TOOL,
                        content=tool_result_text,
                        tool_name=call.tool_name,
                        tool_call_id=call.tool_call_id,
                    )
                )
            history_turns = (
                *history_turns,
                ChatTurn(role=ChatRole.ASSISTANT, content=completion.content),
                *tool_turns,
            )
            completion, fallback_used_this_round = await self._complete_with_fallback(
                agent, system_prompt, history_turns
            )
            used_fallback = used_fallback or fallback_used_this_round

        if escalated:
            conversation.escalate("agent invoked escalate_to_human tool")
            await self._conversations.save(conversation)

        assistant_message = Message(
            id=self._ids.new_id(),
            conversation_id=conversation.id,
            role=MessageRole.ASSISTANT,
            content=completion.content,
            created_at=datetime.now(timezone.utc),
            tokens_used=completion.output_tokens,
            model_used=completion.model_used,
        )
        await self._conversations.append_message(tenant_id, assistant_message)

        await self._analytics.record(
            AnalyticsEvent.create(
                tenant_id,
                AnalyticsEventType.MESSAGE_SENT,
                agent_id=agent.id,
                conversation_id=conversation.id.value,
                properties={
                    "input_tokens": completion.input_tokens,
                    "output_tokens": completion.output_tokens,
                    "used_fallback": used_fallback,
                    "tool_calls": tool_calls_made,
                },
            )
        )
        if used_fallback:
            await self._analytics.record(
                AnalyticsEvent.create(
                    tenant_id, AnalyticsEventType.MODEL_FALLBACK_USED, agent_id=agent.id,
                    conversation_id=conversation.id.value,
                )
            )
        if escalated:
            await self._analytics.record(
                AnalyticsEvent.create(
                    tenant_id, AnalyticsEventType.ESCALATION_TRIGGERED, agent_id=agent.id,
                    conversation_id=conversation.id.value,
                )
            )

        return ChatResponseDTO(
            conversation_id=conversation.id.value,
            message_id=assistant_message.id,
            reply=completion.content,
            model_used=completion.model_used,
            used_fallback_model=used_fallback,
            escalated=escalated,
            tool_calls_made=tuple(tool_calls_made),
            retrieved_context_used=used_rag,
        )

    # ---- internal helpers -------------------------------------------------

    async def _require_operational_tenant(self, tenant_id: TenantId) -> Tenant:
        tenant = await self._tenants.get_by_id(tenant_id)
        if tenant is None:
            raise EntityNotFoundError("Tenant", tenant_id.value)
        if not tenant.is_operational:
            raise InvariantViolationError(
                f"Tenant is not operational (status={tenant.status.value}); chat is disabled."
            )
        return tenant

    async def _require_active_agent(self, tenant_id: TenantId, agent_slug: str) -> Agent:
        agent = await self._agents.get_by_slug(agent_slug, tenant_id)
        if agent is None:
            raise EntityNotFoundError("Agent", agent_slug)
        if agent.status != AgentStatus.ACTIVE:
            raise InvariantViolationError(
                f"Agent '{agent_slug}' is not active (status={agent.status.value})."
            )
        return agent

    async def _enforce_conversation_quota(self, tenant: Tenant) -> None:
        since = datetime.now(timezone.utc) - timedelta(days=30)
        current_count = await self._conversations.count_since(tenant.id, since)
        limit = tenant.limits.max_monthly_conversations
        if current_count >= limit:
            raise QuotaExceededError("monthly_conversations", limit, current_count)

    async def _get_or_create_conversation(
        self,
        tenant_id: TenantId,
        agent_id: AgentId,
        channel,
        external_user_identifier: str,
        conversation_id: str | None,
    ) -> Conversation:
        if conversation_id:
            existing = await self._conversations.get_by_id(ConversationId(conversation_id), tenant_id)
            if existing is not None:
                if existing.status == ConversationStatus.CLOSED:
                    existing.transition_to(ConversationStatus.OPEN)
                return existing
        existing = await self._conversations.get_active_for_external_user(
            tenant_id, agent_id, external_user_identifier
        )
        if existing is not None:
            return existing
        conversation = Conversation.start(tenant_id, agent_id, channel, external_user_identifier)
        await self._conversations.save(conversation)
        await self._analytics.record(
            AnalyticsEvent.create(
                tenant_id, AnalyticsEventType.CONVERSATION_STARTED, agent_id=agent_id,
                conversation_id=conversation.id.value,
            )
        )
        return conversation

    async def _retrieve_context(
        self, tenant_id: TenantId, agent: Agent, query_text: str
    ) -> tuple[str | None, bool]:
        try:
            provider = self._llm_factory.get_provider(agent.model_config_.provider)
            [query_embedding] = await provider.embed([query_text])
            hits = await self._vector_store.query(
                tenant_id, agent.id, query_embedding,
                top_k=_RAG_TOP_K, score_threshold=_RAG_SCORE_THRESHOLD,
            )
        except Exception as exc:  # noqa: BLE001 - RAG is an enhancement, not
            # a hard dependency for chat to function; a vector-store outage
            # must degrade to "no retrieved context" rather than failing
            # the whole chat turn.
            logger.warning("RAG retrieval failed, continuing without context: %s", exc)
            return None, False

        if not hits:
            await self._analytics.record(
                AnalyticsEvent.create(
                    tenant_id, AnalyticsEventType.KNOWLEDGE_QUERY_MISS, agent_id=agent.id,
                    properties={"query_preview": query_text[:120]},
                )
            )
            return None, False

        combined = "\n---\n".join(hit.text for hit in hits)
        return combined, True

    def _build_history_turns(self, conversation: Conversation) -> tuple[ChatTurn, ...]:
        recent = conversation.recent_messages(_CONVERSATION_MEMORY_WINDOW)
        role_map = {
            MessageRole.USER: ChatRole.USER,
            MessageRole.ASSISTANT: ChatRole.ASSISTANT,
            MessageRole.SYSTEM: ChatRole.SYSTEM,
            MessageRole.TOOL: ChatRole.TOOL,
        }
        return tuple(
            ChatTurn(role=role_map[m.role], content=m.content, tool_name=m.tool_name)
            for m in recent
        )

    async def _complete_with_fallback(
        self, agent: Agent, system_prompt: str, history_turns: tuple[ChatTurn, ...]
    ):
        primary_cfg = agent.model_config_
        tools = self._tool_registry.definitions() if self._tool_registry else ()
        request = LLMRequest(
            system_prompt=system_prompt,
            messages=history_turns,
            model_name=primary_cfg.model_name,
            temperature=primary_cfg.temperature,
            max_output_tokens=primary_cfg.max_output_tokens,
            top_p=primary_cfg.top_p,
            tools=tools,
        )
        try:
            provider = self._llm_factory.get_provider(primary_cfg.provider)
            result = await provider.complete(request)
            return result, False
        except LLMProviderError as primary_error:
            if agent.fallback_model_config is None:
                raise
            logger.warning(
                "Primary LLM provider failed (%s), falling back to %s",
                primary_error, agent.fallback_model_config.provider,
            )
            fallback_cfg = agent.fallback_model_config
            fallback_request = LLMRequest(
                system_prompt=system_prompt,
                messages=history_turns,
                model_name=fallback_cfg.model_name,
                temperature=fallback_cfg.temperature,
                max_output_tokens=fallback_cfg.max_output_tokens,
                top_p=fallback_cfg.top_p,
                tools=tools,
            )
            fallback_provider = self._llm_factory.get_provider(fallback_cfg.provider)
            result = await fallback_provider.complete(fallback_request)
            return result, True
