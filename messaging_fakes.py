"""
Assembles the chat orchestration nodes into a LangGraph StateGraph and
exposes a single async entry point with the same input/output contract
as ChatOrchestrationUseCase.execute() - ChatRequestDTO in,
ChatResponseDTO out - so callers can switch between the two
orchestration strategies without touching anything outside the
composition root.

VERIFICATION NOTE: requires `langgraph`, not installable in this sandbox.
Written against LangGraph's documented v0.2+ StateGraph API
(add_node/add_edge/add_conditional_edges/set_entry_point/compile) and
reviewed by hand; not executed.

Graph topology:

    load_context -> scan_and_append_message -> retrieve_knowledge -> generate
                                                                          |
                                          should_continue_tool_loop edge -+
                                          /                            \
                                  execute_tools                      persist -> END
                                        |
                                        +--------(always)--------> generate

This mirrors ChatOrchestrationUseCase.execute() exactly: an unconditional
linear setup phase, then a generate/execute_tools loop bounded by
_MAX_TOOL_CALL_ROUNDS, then a single linear teardown phase. See each
node module's docstring for the line-by-line correspondence to the
original use case.
"""
from __future__ import annotations

from langgraph.graph import END, StateGraph

from src.application.dto.chat_dto import ChatRequestDTO, ChatResponseDTO
from src.infrastructure.llm.orchestration.graphs.chat_graph_deps import ChatGraphDeps
from src.infrastructure.llm.orchestration.graphs.chat_graph_state import ChatGraphState
from src.infrastructure.llm.orchestration.nodes.execute_tools_node import (
    make_execute_tools_node,
    should_continue_tool_loop,
)
from src.infrastructure.llm.orchestration.nodes.generate_node import make_generate_node
from src.infrastructure.llm.orchestration.nodes.load_context_node import make_load_context_node
from src.infrastructure.llm.orchestration.nodes.persist_node import make_persist_node
from src.infrastructure.llm.orchestration.nodes.retrieve_knowledge_node import make_retrieve_knowledge_node
from src.infrastructure.llm.orchestration.nodes.scan_and_append_message_node import (
    make_scan_and_append_message_node,
)


def build_chat_graph(deps: ChatGraphDeps):
    """
    Compiles and returns a runnable LangGraph graph. Construct once per
    process (the graph itself is stateless - all per-request data lives
    in the state dict passed to `.ainvoke()`), the same way
    ProductionLLMProviderFactory or any other DI-container-managed
    singleton is constructed once and reused.
    """
    graph = StateGraph(ChatGraphState)

    graph.add_node("load_context", make_load_context_node(deps))
    graph.add_node("scan_and_append_message", make_scan_and_append_message_node(deps))
    graph.add_node("retrieve_knowledge", make_retrieve_knowledge_node(deps))
    graph.add_node("generate", make_generate_node(deps))
    graph.add_node("execute_tools", make_execute_tools_node(deps))
    graph.add_node("persist", make_persist_node(deps))

    graph.set_entry_point("load_context")
    graph.add_edge("load_context", "scan_and_append_message")
    graph.add_edge("scan_and_append_message", "retrieve_knowledge")
    graph.add_edge("retrieve_knowledge", "generate")

    graph.add_conditional_edges(
        "generate", should_continue_tool_loop, {"execute_tools": "execute_tools", "persist": "persist"}
    )
    graph.add_edge("execute_tools", "generate")
    graph.add_edge("persist", END)

    return graph.compile()


class LangGraphChatOrchestrator:
    """
    Drop-in alternative to ChatOrchestrationUseCase with the identical
    public contract (one async `execute(ChatRequestDTO) -> ChatResponseDTO`
    method) - see composition_root usage notes in this module's
    docstring. Construct with the same dependencies
    ChatOrchestrationUseCase takes; internally they're repackaged into a
    ChatGraphDeps and handed to the compiled graph.
    """

    def __init__(self, deps: ChatGraphDeps) -> None:
        self._deps = deps
        self._graph = build_chat_graph(deps)

    async def execute(self, request: ChatRequestDTO) -> ChatResponseDTO:
        initial_state: ChatGraphState = {
            "tenant_id": request.tenant_id,
            "agent_slug": request.agent_slug,
            "external_user_identifier": request.external_user_identifier,
            "user_message": request.message,
            "channel": request.channel.value,
            "requested_conversation_id": request.conversation_id,
        }

        final_state = await self._graph.ainvoke(initial_state)

        return ChatResponseDTO(
            conversation_id=final_state["conversation_id"],
            message_id=final_state["_assistant_message_id"],
            reply=final_state["final_reply"],
            model_used=final_state["model_used"],
            used_fallback_model=final_state.get("used_fallback_model", False),
            escalated=final_state.get("escalated", False),
            tool_calls_made=tuple(final_state.get("tool_calls_made", [])),
            retrieved_context_used=final_state.get("used_rag", False),
        )
