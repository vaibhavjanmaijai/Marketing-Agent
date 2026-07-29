"""
LangGraph state schema for the chat orchestration graph.

VERIFICATION NOTE: requires `langgraph` and `langchain-core`, not
installable in this sandbox (no network access). Written against
LangGraph's documented v0.2+ StateGraph/TypedDict API and reviewed by
hand; not executed.

This is an ALTERNATIVE orchestration strategy, not a replacement for
ChatOrchestrationUseCase (src/application/use_cases/chat/
chat_orchestration_use_case.py), which remains the default, tested
implementation (106+ tests pass against it via in-memory fakes). This
graph-based path exists because the original spec asked for LangGraph
specifically; it is wired behind the same ChatRequestDTO/ChatResponseDTO
contract so a caller can switch between the two without any change
outside the composition root - see graphs/chat_graph.py's
build_chat_graph() docstring for how to select it.

Design note on why this is a parallel implementation rather than a thin
wrapper around ChatOrchestrationUseCase: LangGraph's node functions
operate on a shared, serializable state dict and are composed via the
graph's own control flow (conditional edges, loops) - they cannot
meaningfully call into another class's private `_method()` helpers and
still be "graph-based orchestration" in the sense the spec asked for.
Each node below re-implements one focused piece of the same logic
ChatOrchestrationUseCase already has (quota checks, RAG retrieval,
fallback completion, tool execution) against the exact same ports, so
the two implementations stay behaviorally equivalent without one being
a fake shell around the other.
"""
from __future__ import annotations

from typing import TypedDict

from src.application.interfaces import ChatTurn, ToolCallRequest


class ChatGraphState(TypedDict, total=False):
    # ---- inputs (set once, never mutated after the entry node) ----
    tenant_id: str
    agent_slug: str
    external_user_identifier: str
    user_message: str
    channel: str
    requested_conversation_id: str | None

    # ---- resolved during load_context ----
    conversation_id: str
    system_prompt: str
    history_turns: list[ChatTurn]

    # ---- populated by retrieve_knowledge ----
    retrieved_context: str | None
    used_rag: bool

    # ---- populated by generate / execute_tools (the loop) ----
    pending_tool_calls: list[ToolCallRequest]
    tool_round: int
    used_fallback_model: bool
    final_reply: str
    model_used: str
    escalated: bool
    tool_calls_made: list[str]

    # ---- error/control signaling ----
    error: str | None

    # ---- private, runtime-only fields (not part of the public contract) ----
    # Carried as live objects rather than IDs/dicts - safe because this
    # graph runs in-process and is never checkpointed/serialized; see
    # load_context_node.py's docstring for the reasoning.
    # _agent: Agent
    # _tenant: Tenant
    # _conversation: Conversation
    # _last_completion: LLMCompletionResult
