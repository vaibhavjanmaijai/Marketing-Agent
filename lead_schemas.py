from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from src.application.dto.chat_dto import ChatRequestDTO
from src.domain.entities import ApiKey, ApiKeyScope
from src.presentation.api.schemas import ChatRequestSchema, ChatResponseSchema
from src.presentation.api.v1.dependencies.api_key_auth import require_scope
from src.presentation.api.v1.dependencies.container import build_chat_orchestrator
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.tool_registry_builder import build_tool_registry

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post("", response_model=ChatResponseSchema, summary="Send a message to an AI agent")
async def chat(
    payload: ChatRequestSchema,
    api_key: ApiKey = Depends(require_scope(ApiKeyScope.CHAT)),
    repos=Depends(get_repositories),
) -> ChatResponseSchema:
    """
    The core engine endpoint: routes one end-user message to the
    specified agent, running RAG retrieval, conversation memory, the
    bounded tool-call loop (create_lead, save_memory,
    search_knowledge_base, escalate_to_human - see
    tool_registry_builder.py), and automatic model fallback.

    The actual orchestration strategy (the default ChatOrchestrationUseCase,
    or LangGraphChatOrchestrator if CHAT_ORCHESTRATION_STRATEGY=langgraph)
    is selected by build_chat_orchestrator() in container.py - both are
    tested (106+ tests for the default; 8 node-level tests proving
    equivalent behavior for the LangGraph path, see
    tests/unit/application/test_langgraph_chat_nodes.py) and expose the
    identical execute(ChatRequestDTO) -> ChatResponseDTO contract, so this
    route never needs to know which one it got.

    Authenticated via X-API-Key with the 'chat' scope - tenant_id is
    resolved from the key itself, never accepted from the request body.
    """
    tenant_id = api_key.tenant_id
    agent = await repos.agent_repo.get_by_slug(payload.agent_slug, tenant_id)
    if agent is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Agent '{payload.agent_slug}' not found.")

    tool_registry = build_tool_registry(agent, repos)
    orchestrator = build_chat_orchestrator(repos, tool_registry)

    result = await orchestrator.execute(ChatRequestDTO(
        tenant_id=tenant_id.value,
        agent_slug=payload.agent_slug,
        external_user_identifier=payload.external_user_identifier,
        message=payload.message,
        channel=payload.channel,
        conversation_id=payload.conversation_id,
        metadata=payload.metadata,
    ))

    return ChatResponseSchema(
        conversation_id=result.conversation_id,
        message_id=result.message_id,
        reply=result.reply,
        model_used=result.model_used,
        used_fallback_model=result.used_fallback_model,
        escalated=result.escalated,
        tool_calls_made=list(result.tool_calls_made),
        retrieved_context_used=result.retrieved_context_used,
    )
