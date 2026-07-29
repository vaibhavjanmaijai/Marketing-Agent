from __future__ import annotations
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class SupportTicketDTO:
    id: str
    tenant_id: str
    conversation_id: str
    external_user_identifier: str
    contact_phone: str | None
    contact_email: str | None
    category: str
    priority: str
    status: str
    subject: str
    summary: str
    resolution: str | None
    escalated_to_human: bool
    escalation_reason: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class CreateSupportTicketRequestDTO:
    tenant_id: str
    agent_slug: str
    external_user_identifier: str
    message: str
    contact_phone: str | None = None
    contact_email: str | None = None
    channel: str = "api"
    conversation_id: str | None = None


@dataclass(frozen=True, slots=True)
class SupportChatResponseDTO:
    conversation_id: str
    message_id: str
    reply: str
    escalated: bool
    escalation_reason: str | None
    suggested_actions: list[str]
    model_used: str
    ticket_id: str | None


@dataclass(frozen=True, slots=True)
class ListTicketsRequestDTO:
    tenant_id: str
    status: str | None = None
    priority: str | None = None
    escalated_only: bool = False
    limit: int = 50
    offset: int = 0
