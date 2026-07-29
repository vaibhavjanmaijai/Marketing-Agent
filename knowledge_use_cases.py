from __future__ import annotations

from src.application.dto.lead_dto import CaptureLeadRequestDTO
from src.application.dto.memory_dto import RememberFactRequestDTO
from src.application.interfaces import ToolDefinition, VectorStorePort
from src.application.use_cases.chat.tool_registry import (
    AgentTool,
    ToolExecutionContext,
    ToolExecutionResult,
)
from src.application.use_cases.lead.lead_use_cases import CaptureLeadUseCase
from src.application.use_cases.memory.memory_use_cases import RememberFactUseCase
from src.domain.entities import LeadSource, MemoryType

"""
Concrete tools available to chat agents. Each tool is a thin adapter: it
translates the LLM's JSON tool-call arguments into an application-layer
DTO, calls the corresponding use case, and turns the result back into a
short string the LLM reads as the tool result. No business logic lives
here - CaptureLeadUseCase/RememberFactUseCase/etc remain the single
source of truth for that, exactly as ToolRegistry's docstring specifies.

These tools are deliberately NOT registered automatically for every
agent - the composition root decides which tools an agent gets (e.g. an
Apna Mestri construction agent gets CreateLeadTool; whether a
ChooseAgain.in relationship-platform agent should too is a product
decision made at agent-config time, not hardcoded here).
"""


class CreateLeadTool(AgentTool):
    """Lets the agent capture a lead's contact info mid-conversation, e.g.
    when a user shares a phone number wanting a quotation callback."""

    def __init__(self, capture_lead_use_case: CaptureLeadUseCase, agent_slug: str) -> None:
        self._use_case = capture_lead_use_case
        self._agent_slug = agent_slug

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="create_lead",
            description=(
                "Capture a potential customer's contact details so the team can follow up. "
                "Use this as soon as the user shares a phone number or email and expresses "
                "interest, even before the conversation is fully resolved."
            ),
            parameters_schema={
                "type": "object",
                "properties": {
                    "contact_name": {"type": "string", "description": "The user's name, if known."},
                    "contact_email": {"type": "string", "description": "The user's email address, if shared."},
                    "contact_phone": {"type": "string", "description": "The user's phone number, if shared."},
                    "notes": {"type": "string", "description": "Brief context about what they're interested in."},
                },
                "required": [],
            },
        )

    async def execute(self, context: ToolExecutionContext, tool_input: dict) -> ToolExecutionResult:
        contact_email = tool_input.get("contact_email")
        contact_phone = tool_input.get("contact_phone")
        if not contact_email and not contact_phone:
            return ToolExecutionResult(
                success=False,
                result_content="Cannot create a lead without an email or phone number. Ask the user for one.",
                error="missing_contact_info",
            )
        try:
            lead = await self._use_case.execute(CaptureLeadRequestDTO(
                tenant_id=context.tenant_id.value,
                agent_slug=self._agent_slug,
                source=LeadSource.CHAT_WIDGET,
                contact_name=tool_input.get("contact_name"),
                contact_email=contact_email,
                contact_phone=contact_phone,
                source_conversation_id=context.conversation_id,
                qualification_data={"notes": tool_input.get("notes", "")} if tool_input.get("notes") else {},
            ))
        except Exception as exc:  # noqa: BLE001 - tool execution failures
            # must surface as a recoverable tool-error message back to
            # the model (per ToolRegistry.execute's own broad catch one
            # layer up), not bubble as an unhandled exception that aborts
            # the chat turn - this inner catch additionally gives a more
            # specific, on-topic error message than the registry's generic
            # fallback would.
            return ToolExecutionResult(
                success=False, result_content="Something went wrong saving the lead. Please try again.", error=str(exc),
            )

        return ToolExecutionResult(
            success=True,
            result_content=f"Lead captured successfully (id: {lead.id}). The team will follow up soon.",
            side_effect_summary={"lead_id": lead.id, "status": lead.status.value},
        )


class SaveMemoryTool(AgentTool):
    """Lets the agent persist a durable fact about the end-user for recall
    in future conversations (e.g. their preferred contact channel)."""

    def __init__(self, remember_fact_use_case: RememberFactUseCase, agent_slug: str) -> None:
        self._use_case = remember_fact_use_case
        self._agent_slug = agent_slug

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="save_memory",
            description=(
                "Remember a durable fact about this user for future conversations, e.g. their "
                "company name, preferred contact method, or an ongoing project detail. Do not "
                "use this for one-off conversational context that won't matter later."
            ),
            parameters_schema={
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "A short label for the fact, e.g. 'company_location'."},
                    "value": {"type": "string", "description": "The fact itself, e.g. 'Hyderabad'."},
                },
                "required": ["key", "value"],
            },
        )

    async def execute(self, context: ToolExecutionContext, tool_input: dict) -> ToolExecutionResult:
        key = tool_input.get("key")
        value = tool_input.get("value")
        if not key or not value:
            return ToolExecutionResult(
                success=False, result_content="Both 'key' and 'value' are required to save a memory.",
                error="missing_arguments",
            )
        try:
            item = await self._use_case.execute(RememberFactRequestDTO(
                tenant_id=context.tenant_id.value,
                agent_slug=self._agent_slug,
                external_user_identifier=context.external_user_identifier,
                memory_type=MemoryType.FACT,
                key=key,
                value=value,
            ))
        except Exception as exc:  # noqa: BLE001 - same rationale as CreateLeadTool
            return ToolExecutionResult(
                success=False, result_content="Could not save that memory. Continuing the conversation.", error=str(exc),
            )
        return ToolExecutionResult(success=True, result_content=f"Remembered: {item.key} = {item.value}")


class SearchKnowledgeBaseTool(AgentTool):
    """
    Lets the agent explicitly trigger a fresh knowledge-base search mid-
    conversation, supplementing the RAG context ChatOrchestrationUseCase
    already retrieves automatically for the user's initial message - this
    tool matters most in multi-turn conversations where a later question
    needs different context than what was retrieved for the first message.
    """

    def __init__(self, vector_store: VectorStorePort, embed_fn, agent_slug: str) -> None:
        self._vector_store = vector_store
        self._embed_fn = embed_fn  # async callable: list[str] -> list[list[float]]
        self._agent_slug = agent_slug

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="search_knowledge_base",
            description="Search the company knowledge base for information relevant to a specific question.",
            parameters_schema={
                "type": "object",
                "properties": {"query": {"type": "string", "description": "What to search for."}},
                "required": ["query"],
            },
        )

    async def execute(self, context: ToolExecutionContext, tool_input: dict) -> ToolExecutionResult:
        query = tool_input.get("query")
        if not query:
            return ToolExecutionResult(success=False, result_content="A 'query' is required.", error="missing_arguments")
        try:
            [embedding] = await self._embed_fn([query])
            hits = await self._vector_store.query(
                context.tenant_id, context.agent_id, embedding, top_k=3, score_threshold=0.15,
            )
        except Exception as exc:  # noqa: BLE001 - same rationale as CreateLeadTool
            return ToolExecutionResult(
                success=False, result_content="Knowledge base search is temporarily unavailable.", error=str(exc),
            )
        if not hits:
            return ToolExecutionResult(success=True, result_content="No relevant information found in the knowledge base.")
        combined = "\n---\n".join(h.text for h in hits)
        return ToolExecutionResult(success=True, result_content=combined)


class EscalateToHumanTool(AgentTool):
    """
    Lets the agent signal that a human should take over. This tool has no
    side effect of its own beyond returning success - ChatOrchestrationUseCase
    specifically checks for this tool's name and success to drive
    Conversation.escalate() (see chat_orchestration_use_case.py's main
    loop), so this tool's only real job is existing as a name the model
    can call; the actual state transition is the use case's
    responsibility, not this tool's.
    """

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="escalate_to_human",
            description=(
                "Escalate this conversation to a human team member. Use this when the user "
                "explicitly asks for a human, expresses frustration the agent can't resolve, "
                "or the request is outside what the agent can help with."
            ),
            parameters_schema={
                "type": "object",
                "properties": {"reason": {"type": "string", "description": "Why this needs human attention."}},
                "required": ["reason"],
            },
        )

    async def execute(self, context: ToolExecutionContext, tool_input: dict) -> ToolExecutionResult:
        reason = tool_input.get("reason", "User requested human assistance.")
        return ToolExecutionResult(
            success=True,
            result_content="This conversation has been flagged for a team member to follow up.",
            side_effect_summary={"reason": reason},
        )
