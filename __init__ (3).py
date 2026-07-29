from __future__ import annotations

from src.application.use_cases.chat.agent_tools import (
    CreateLeadTool,
    EscalateToHumanTool,
    SaveMemoryTool,
    SearchKnowledgeBaseTool,
)
from src.application.use_cases.chat.tool_registry import AgentTool, ToolRegistry
from src.application.use_cases.lead.lead_use_cases import CaptureLeadUseCase
from src.application.use_cases.memory.memory_use_cases import RememberFactUseCase
from src.domain.entities import Agent
from src.presentation.api.v1.dependencies.container import (
    RequestScopedRepositories,
    get_llm_provider_factory,
    get_vector_store,
)

# Every tool listed here is available to every active agent by default.
# This is a reasonable platform-wide default (every agent can capture
# leads, remember facts, search its own knowledge base, and escalate) -
# if a future requirement needs per-agent tool restriction (e.g. "this
# agent should never be allowed to escalate"), that's a one-line filter
# here keyed off Agent.metadata or a new Agent field, not a structural
# change to this function.
_DEFAULT_TOOL_NAMES = ("create_lead", "save_memory", "search_knowledge_base", "escalate_to_human")


def build_tool_registry(agent: Agent, repos: RequestScopedRepositories) -> ToolRegistry:
    """
    Constructs the ToolRegistry for one chat turn, scoped to one specific
    agent (tools need agent.slug to call use cases correctly-scoped, and
    need the agent's own model provider for the search tool's embedding
    calls). Called fresh per-request in the chat router rather than
    cached, since it closes over request-scoped repositories
    (RequestScopedRepositories.build() is itself called fresh per
    request - see db_session.py).
    """
    capture_lead_use_case = CaptureLeadUseCase(repos.lead_repo, repos.agent_repo, repos.analytics_repo)
    remember_fact_use_case = RememberFactUseCase(
        repos.memory_repo, repos.agent_repo, get_vector_store(), get_llm_provider_factory(),
    )

    llm_provider = get_llm_provider_factory().get_provider(agent.model_config_.provider)

    tools: list[AgentTool] = [
        CreateLeadTool(capture_lead_use_case, agent.slug),
        SaveMemoryTool(remember_fact_use_case, agent.slug),
        SearchKnowledgeBaseTool(get_vector_store(), llm_provider.embed, agent.slug),
        EscalateToHumanTool(),
    ]
    return ToolRegistry(tools)
