from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from src.domain.exceptions import InvalidStateTransitionError
from src.domain.value_objects import TenantId
from src.domain.value_objects.identifiers import ConversationId
import uuid


class TicketCategory(str, Enum):
    PRICING = "pricing"
    AVAILABILITY = "availability"
    BOOKING = "booking"
    COMPLAINT = "complaint"
    VENDOR_QUERY = "vendor_query"
    PAYMENT = "payment"
    GENERAL = "general"
    TECHNICAL = "technical"


class TicketPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TicketStatus(str, Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    WAITING_CUSTOMER = "waiting_customer"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    CLOSED = "closed"


_VALID_TRANSITIONS = {
    TicketStatus.OPEN: {TicketStatus.IN_PROGRESS, TicketStatus.ESCALATED, TicketStatus.RESOLVED},
    TicketStatus.IN_PROGRESS: {TicketStatus.WAITING_CUSTOMER, TicketStatus.ESCALATED, TicketStatus.RESOLVED},
    TicketStatus.WAITING_CUSTOMER: {TicketStatus.IN_PROGRESS, TicketStatus.CLOSED},
    TicketStatus.ESCALATED: {TicketStatus.IN_PROGRESS, TicketStatus.RESOLVED},
    TicketStatus.RESOLVED: {TicketStatus.CLOSED, TicketStatus.OPEN},
    TicketStatus.CLOSED: set(),
}


@dataclass(slots=True)
class SupportTicket:
    id: str
    tenant_id: TenantId
    conversation_id: str
    external_user_identifier: str
    contact_phone: str | None
    contact_email: str | None
    category: TicketCategory
    priority: TicketPriority
    status: TicketStatus
    subject: str
    summary: str
    resolution: str | None
    escalated_to_human: bool
    escalation_reason: str | None
    ai_suggested_actions: list[str]
    metadata: dict
    created_at: datetime
    updated_at: datetime

    @staticmethod
    def create(
        tenant_id: TenantId,
        conversation_id: str,
        external_user_identifier: str,
        subject: str,
        category: TicketCategory = TicketCategory.GENERAL,
        priority: TicketPriority = TicketPriority.MEDIUM,
        contact_phone: str | None = None,
        contact_email: str | None = None,
    ) -> "SupportTicket":
        now = datetime.now(timezone.utc)
        return SupportTicket(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            external_user_identifier=external_user_identifier,
            contact_phone=contact_phone,
            contact_email=contact_email,
            category=category,
            priority=priority,
            status=TicketStatus.OPEN,
            subject=subject,
            summary="",
            resolution=None,
            escalated_to_human=False,
            escalation_reason=None,
            ai_suggested_actions=[],
            metadata={},
            created_at=now,
            updated_at=now,
        )

    def transition_to(self, new_status: TicketStatus) -> None:
        if new_status not in _VALID_TRANSITIONS.get(self.status, set()):
            raise InvalidStateTransitionError("SupportTicket", self.status.value, new_status.value)
        self.status = new_status
        self.updated_at = datetime.now(timezone.utc)

    def escalate(self, reason: str) -> None:
        self.escalated_to_human = True
        self.escalation_reason = reason
        self.transition_to(TicketStatus.ESCALATED)

    def resolve(self, resolution: str) -> None:
        self.resolution = resolution
        self.transition_to(TicketStatus.RESOLVED)
