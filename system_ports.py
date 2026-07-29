"""
Agent 2 — Customer Support AI use cases.

Answers service questions, pricing, labour availability, vendor info,
order tracking, FAQs. Escalates to humans when needed. Creates and
tracks support tickets for every conversation.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from src.application.dto.chat_dto import ChatRequestDTO, ChatResponseDTO
from src.application.dto.support_dto import (
    CreateSupportTicketRequestDTO,
    ListTicketsRequestDTO,
    SupportChatResponseDTO,
    SupportTicketDTO,
)
from src.application.interfaces import LLMProviderFactory
from src.application.use_cases.chat.chat_orchestration_use_case import ChatOrchestrationUseCase
from src.application.use_cases.chat.tool_registry import ToolRegistry
from src.domain.entities.support_ticket import (
    SupportTicket,
    TicketCategory,
    TicketPriority,
    TicketStatus,
)
from src.domain.exceptions import EntityNotFoundError
from src.domain.repositories import (
    AgentRepository,
    AnalyticsRepository,
    ConversationRepository,
    TenantRepository,
)
from src.domain.services import PromptInjectionGuard, SystemPromptAssembler
from src.domain.value_objects import TenantId
from src.infrastructure.persistence.in_memory.support_ticket_repository import SupportTicketRepository
from src.application.interfaces import CachePort, IdGeneratorPort, VectorStorePort

logger = logging.getLogger(__name__)

# Keywords that auto-trigger human escalation
_ESCALATION_TRIGGERS = frozenset([
    "speak to human", "talk to human", "human agent", "manager",
    "complaint", "legal", "lawsuit", "fraud", "cheat", "refund urgent",
    "emergency", "accident", "injury", "police",
])


def _detect_escalation_needed(message: str) -> tuple[bool, str | None]:
    msg_lower = message.lower()
    for trigger in _ESCALATION_TRIGGERS:
        if trigger in msg_lower:
            return True, f"User message triggered escalation keyword: '{trigger}'"
    return False, None


def _classify_ticket(message: str) -> tuple[TicketCategory, TicketPriority]:
    msg_lower = message.lower()
    if any(w in msg_lower for w in ["price", "rate", "cost", "charge", "fee", "rupee", "rs."]):
        return TicketCategory.PRICING, TicketPriority.MEDIUM
    if any(w in msg_lower for w in ["available", "availability", "when", "schedule", "book", "date"]):
        return TicketCategory.AVAILABILITY, TicketPriority.MEDIUM
    if any(w in msg_lower for w in ["payment", "paid", "refund", "invoice", "bill"]):
        return TicketCategory.PAYMENT, TicketPriority.HIGH
    if any(w in msg_lower for w in ["complaint", "problem", "issue", "bad", "worst", "fraud", "cheat"]):
        return TicketCategory.COMPLAINT, TicketPriority.HIGH
    if any(w in msg_lower for w in ["vendor", "material", "cement", "steel", "supplier"]):
        return TicketCategory.VENDOR_QUERY, TicketPriority.LOW
    return TicketCategory.GENERAL, TicketPriority.LOW


class HandleSupportChatUseCase:
    """
    Handles an inbound support message end-to-end:
    1. Checks for escalation triggers in the message
    2. Creates or retrieves a support ticket for the conversation
    3. Routes the message through ChatOrchestrationUseCase with the support agent
    4. Updates ticket status based on the agent's response
    5. Returns the reply with ticket context
    """

    def __init__(
        self,
        ticket_repo: SupportTicketRepository,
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
        self._ticket_repo = ticket_repo
        self._chat_uc = ChatOrchestrationUseCase(
            tenant_repo=tenant_repo,
            agent_repo=agent_repo,
            conversation_repo=conversation_repo,
            analytics_repo=analytics_repo,
            llm_factory=llm_factory,
            vector_store=vector_store,
            cache=cache,
            id_generator=id_generator,
            prompt_assembler=prompt_assembler,
            injection_guard=injection_guard,
            tool_registry=tool_registry,
        )
        self._agent_repo = agent_repo

    async def execute(self, req: CreateSupportTicketRequestDTO) -> SupportChatResponseDTO:
        tenant_id = TenantId(req.tenant_id)

        # Check message for escalation triggers before sending to AI
        needs_escalation, escalation_reason = _detect_escalation_needed(req.message)
        category, priority = _classify_ticket(req.message)

        # Get or create ticket for this conversation
        ticket: SupportTicket | None = None
        if req.conversation_id:
            ticket = await self._ticket_repo.get_by_conversation(req.conversation_id, tenant_id)

        # Route through the core chat orchestration engine
        chat_result: ChatResponseDTO = await self._chat_uc.execute(ChatRequestDTO(
            tenant_id=req.tenant_id,
            agent_slug=req.agent_slug,
            external_user_identifier=req.external_user_identifier,
            message=req.message,
            channel=req.channel,
            conversation_id=req.conversation_id,
        ))

        # Create ticket if this is a new conversation
        if ticket is None:
            subject = req.message[:80] + ("..." if len(req.message) > 80 else "")
            ticket = SupportTicket.create(
                tenant_id=tenant_id,
                conversation_id=chat_result.conversation_id,
                external_user_identifier=req.external_user_identifier,
                subject=subject,
                category=category,
                priority=priority if not needs_escalation else TicketPriority.URGENT,
                contact_phone=req.contact_phone,
                contact_email=req.contact_email,
            )

        # Apply escalation if triggered by message keywords or agent
        final_escalation = needs_escalation or chat_result.escalated
        final_escalation_reason = escalation_reason

        if chat_result.escalated and not escalation_reason:
            final_escalation_reason = "AI agent determined human escalation is needed"

        if final_escalation and ticket.status != TicketStatus.ESCALATED:
            ticket.escalate(final_escalation_reason or "Escalation triggered")
        elif ticket.status == TicketStatus.OPEN:
            ticket.transition_to(TicketStatus.IN_PROGRESS)

        await self._ticket_repo.save(ticket)

        # Generate suggested next actions based on category
        suggested_actions = _get_suggested_actions(category, final_escalation)

        return SupportChatResponseDTO(
            conversation_id=chat_result.conversation_id,
            message_id=chat_result.message_id,
            reply=chat_result.reply,
            escalated=final_escalation,
            escalation_reason=final_escalation_reason,
            suggested_actions=suggested_actions,
            model_used=chat_result.model_used,
            ticket_id=ticket.id,
        )


class ListSupportTicketsUseCase:
    def __init__(self, ticket_repo: SupportTicketRepository) -> None:
        self._ticket_repo = ticket_repo

    async def execute(self, req: ListTicketsRequestDTO) -> list[SupportTicketDTO]:
        tenant_id = TenantId(req.tenant_id)
        status = TicketStatus(req.status) if req.status else None
        priority = TicketPriority(req.priority) if req.priority else None
        tickets = await self._ticket_repo.list_by_tenant(
            tenant_id, status=status, priority=priority,
            escalated_only=req.escalated_only, limit=req.limit, offset=req.offset,
        )
        return [_to_dto(t) for t in tickets]


class ResolveTicketUseCase:
    def __init__(self, ticket_repo: SupportTicketRepository) -> None:
        self._ticket_repo = ticket_repo

    async def execute(self, tenant_id_str: str, ticket_id: str, resolution: str) -> SupportTicketDTO:
        tenant_id = TenantId(tenant_id_str)
        ticket = await self._ticket_repo.get_by_id(ticket_id, tenant_id)
        if ticket is None:
            raise EntityNotFoundError("SupportTicket", ticket_id)
        ticket.resolve(resolution)
        await self._ticket_repo.save(ticket)
        return _to_dto(ticket)


def _get_suggested_actions(category: TicketCategory, escalated: bool) -> list[str]:
    if escalated:
        return ["Contact human agent via WhatsApp: +91-XXXXXXXXXX", "Email: support@apnamestri.com"]
    actions_map = {
        TicketCategory.PRICING: ["View rate card at apnamestri.com/rates", "Request custom quote"],
        TicketCategory.AVAILABILITY: ["Book now at apnamestri.com", "Check availability calendar"],
        TicketCategory.PAYMENT: ["View invoice", "Contact accounts team"],
        TicketCategory.COMPLAINT: ["File formal complaint", "Speak to supervisor"],
        TicketCategory.VENDOR_QUERY: ["Browse vendors at apnamestri.com/vendors", "Contact vendor directly"],
        TicketCategory.GENERAL: ["Visit apnamestri.com for more info", "WhatsApp us: +91-XXXXXXXXXX"],
    }
    return actions_map.get(category, ["Visit apnamestri.com"])


def _to_dto(t: SupportTicket) -> SupportTicketDTO:
    return SupportTicketDTO(
        id=t.id,
        tenant_id=t.tenant_id.value,
        conversation_id=t.conversation_id,
        external_user_identifier=t.external_user_identifier,
        contact_phone=t.contact_phone,
        contact_email=t.contact_email,
        category=t.category.value,
        priority=t.priority.value,
        status=t.status.value,
        subject=t.subject,
        summary=t.summary,
        resolution=t.resolution,
        escalated_to_human=t.escalated_to_human,
        escalation_reason=t.escalation_reason,
        created_at=t.created_at.isoformat(),
        updated_at=t.updated_at.isoformat(),
    )
