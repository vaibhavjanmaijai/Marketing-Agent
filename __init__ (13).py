from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from src.application.interfaces import ToolDefinition
from src.domain.value_objects import AgentId, TenantId


@dataclass(frozen=True, slots=True)
class ToolExecutionContext:
    """Everything a tool needs to know about the call site, without the
    tool itself needing access to the whole DI container."""

    tenant_id: TenantId
    agent_id: AgentId
    external_user_identifier: str
    conversation_id: str


@dataclass(frozen=True, slots=True)
class ToolExecutionResult:
    success: bool
    result_content: str  # Fed back to the LLM as the tool result message
    error: str | None = None
    side_effect_summary: dict | None = None  # For analytics/audit, not sent to the LLM


class AgentTool(ABC):
    """
    Base class for every tool an agent can call mid-conversation (e.g.
    create_lead, search_knowledge_base, save_memory, escalate_to_human).
    Each tool wraps exactly one application use case - tools never embed
    business logic themselves, they translate LLM-supplied arguments into
    a use case call and the use case's result back into a string the LLM
    can read.
    """

    @property
    @abstractmethod
    def definition(self) -> ToolDefinition: ...

    @abstractmethod
    async def execute(self, context: ToolExecutionContext, tool_input: dict) -> ToolExecutionResult: ...


class ToolRegistry:
    """
    Holds the set of tools available to an agent and dispatches tool calls
    by name. An agent's available tool set can be filtered (e.g. a
    ChooseAgain agent should never have access to Apna Mestri's
    "collect_quotation" tool) - that filtering happens where the registry
    is constructed per-agent in the composition root, not here.
    """

    def __init__(self, tools: list[AgentTool]) -> None:
        self._tools: dict[str, AgentTool] = {t.definition.name: t for t in tools}

    def definitions(self) -> tuple[ToolDefinition, ...]:
        return tuple(t.definition for t in self._tools.values())

    def has_tool(self, name: str) -> bool:
        return name in self._tools

    async def execute(
        self, tool_name: str, context: ToolExecutionContext, tool_input: dict
    ) -> ToolExecutionResult:
        tool = self._tools.get(tool_name)
        if tool is None:
            return ToolExecutionResult(
                success=False,
                result_content=f"Tool '{tool_name}' is not available.",
                error="unknown_tool",
            )
        try:
            return await tool.execute(context, tool_input)
        except Exception as exc:  # noqa: BLE001 - deliberately broad: a tool
            # failure must never crash the chat turn or take down the whole
            # conversation; it's surfaced to the LLM as a tool error message
            # instead, so the agent can recover gracefully (e.g. apologize
            # and offer to escalate) rather than the user seeing a 500.
            return ToolExecutionResult(
                success=False,
                result_content=f"Tool '{tool_name}' failed to execute.",
                error=str(exc),
            )
