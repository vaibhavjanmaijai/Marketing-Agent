from __future__ import annotations

from src.application.interfaces import ChatRole, ChatTurn
from src.application.use_cases.chat.tool_registry import ToolExecutionContext
from src.domain.value_objects import TenantId

from src.infrastructure.llm.orchestration.graphs.chat_graph_deps import ChatGraphDeps
from src.infrastructure.llm.orchestration.graphs.chat_graph_state import ChatGraphState

_MAX_TOOL_CALL_ROUNDS = 4


def make_execute_tools_node(deps: ChatGraphDeps):
    """
    Equivalent to one iteration of the `while completion.requested_tool_use
    and rounds < _MAX_TOOL_CALL_ROUNDS` loop body in
    ChatOrchestrationUseCase.execute() (lines 159-193): executes every
    pending tool call, records escalate_to_human specifically, appends
    the assistant's tool-call turn plus every tool result turn to
    history, and increments the round counter.

    This node's outgoing edge in chat_graph.py is unconditional, always
    routing back to `generate` - the conditional decision of whether to
    enter this node at all (i.e. whether to keep looping) lives on
    GENERATE's outgoing edge instead (see should_continue_tool_loop's
    docstring below for why that placement matters).
    """

    async def execute_tools(state: ChatGraphState) -> ChatGraphState:
        tenant_id = TenantId(state["tenant_id"])
        agent = state["_agent"]
        conversation = state["_conversation"]
        completion = state["_last_completion"]

        tool_calls_made = list(state.get("tool_calls_made", []))
        escalated = state.get("escalated", False)
        tool_turns: list[ChatTurn] = []

        for call in state["pending_tool_calls"]:
            tool_calls_made.append(call.tool_name)
            if deps.tool_registry is None or not deps.tool_registry.has_tool(call.tool_name):
                tool_result_text = f"Tool '{call.tool_name}' is not available."
            else:
                ctx = ToolExecutionContext(
                    tenant_id=tenant_id, agent_id=agent.id,
                    external_user_identifier=state["external_user_identifier"],
                    conversation_id=conversation.id.value,
                )
                result = await deps.tool_registry.execute(call.tool_name, ctx, call.tool_input)
                tool_result_text = result.result_content
                if call.tool_name == "escalate_to_human" and result.success:
                    escalated = True
            tool_turns.append(
                ChatTurn(role=ChatRole.TOOL, content=tool_result_text, tool_name=call.tool_name, tool_call_id=call.tool_call_id)
            )

        new_history = (
            *state["history_turns"],
            ChatTurn(role=ChatRole.ASSISTANT, content=completion.content),
            *tool_turns,
        )

        return {
            **state,
            "history_turns": list(new_history),
            "tool_calls_made": tool_calls_made,
            "escalated": escalated,
            "tool_round": state.get("tool_round", 0) + 1,
        }

    return execute_tools


def should_continue_tool_loop(state: ChatGraphState) -> str:
    """
    Conditional-edge function attached to the GENERATE node's outgoing
    edge (not execute_tools' - see chat_graph.py), mirroring the use
    case's `while completion.requested_tool_use and rounds <
    _MAX_TOOL_CALL_ROUNDS` condition exactly.

    This must run right after `generate` produces a fresh completion,
    because that completion's `pending_tool_calls` is the thing being
    tested - by the time `execute_tools` finishes, those tool calls have
    already been executed and are no longer meaningful for deciding
    whether to loop again; only the NEXT generate call's result can
    answer that. Routing this decision after execute_tools instead (an
    earlier draft of this function did exactly that) would test stale
    data and never make the use case's actual loop-continuation decision.
    """
    has_pending_tool_calls = bool(state.get("pending_tool_calls"))
    rounds = state.get("tool_round", 0)
    if has_pending_tool_calls and rounds < _MAX_TOOL_CALL_ROUNDS:
        return "execute_tools"
    return "persist"
