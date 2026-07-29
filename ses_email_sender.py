from __future__ import annotations

import logging
from datetime import datetime, timezone

from src.application.interfaces import ChatRole, ChatTurn
from src.domain.entities import AnalyticsEvent, AnalyticsEventType, Message, MessageRole
from src.domain.exceptions import PromptInjectionDetectedError
from src.domain.value_objects import TenantId

from src.infrastructure.llm.orchestration.graphs.chat_graph_deps import ChatGraphDeps
from src.infrastructure.llm.orchestration.graphs.chat_graph_state import ChatGraphState

logger = logging.getLogger(__name__)

_CONVERSATION_MEMORY_WINDOW = 20

_ROLE_MAP = {
    MessageRole.USER: ChatRole.USER,
    MessageRole.ASSISTANT: ChatRole.ASSISTANT,
    MessageRole.SYSTEM: ChatRole.SYSTEM,
    MessageRole.TOOL: ChatRole.TOOL,
}


def make_scan_and_append_message_node(deps: ChatGraphDeps):
    """
    Equivalent to chat_orchestration_use_case.py lines 118-150: scans the
    inbound message for prompt injection (raising and recording an
    ERROR_OCCURRED analytics event if flagged, identical to the use
    case's behavior), then persists the user message and rebuilds the
    in-memory conversation's message list before computing the history
    window - this exact ordering matters because the new user message
    must be included in what's sent to the LLM as history.
    """

    async def scan_and_append_message(state: ChatGraphState) -> ChatGraphState:
        tenant_id = TenantId(state["tenant_id"])
        agent = state["_agent"]
        conversation = state["_conversation"]

        scan = deps.injection_guard.scan(state["user_message"])
        if scan.is_suspicious:
            logger.warning(
                "Prompt injection attempt blocked: tenant=%s agent=%s patterns=%s",
                tenant_id, agent.id, scan.matched_patterns,
            )
            await deps.analytics_repo.record(
                AnalyticsEvent.create(
                    tenant_id, AnalyticsEventType.ERROR_OCCURRED, agent_id=agent.id,
                    conversation_id=conversation.id.value,
                    properties={"reason": "prompt_injection_blocked", "patterns": list(scan.matched_patterns)},
                )
            )
            raise PromptInjectionDetectedError(
                "Your message could not be processed. Please rephrase your question."
            )

        user_message = Message(
            id=deps.id_generator.new_id(),
            conversation_id=conversation.id,
            role=MessageRole.USER,
            content=state["user_message"],
            created_at=datetime.now(timezone.utc),
        )
        await deps.conversation_repo.append_message(tenant_id, user_message)
        conversation.append_message(user_message)

        history_turns = [
            ChatTurn(role=_ROLE_MAP[m.role], content=m.content, tool_name=m.tool_name)
            for m in conversation.recent_messages(_CONVERSATION_MEMORY_WINDOW)
        ]

        return {**state, "history_turns": history_turns, "_conversation": conversation}

    return scan_and_append_message
