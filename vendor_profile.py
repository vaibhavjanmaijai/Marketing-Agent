from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from src.domain.exceptions import InvalidStateTransitionError, InvariantViolationError
from src.domain.value_objects import AgentId, ConversationId, LeadId, TenantId


class LeadStatus(str, Enum):
    NEW = "new"
    QUALIFYING = "qualifying"
    QUALIFIED = "qualified"
    DISQUALIFIED = "disqualified"
    CONTACTED = "contacted"
    CONVERTED = "converted"
    LOST = "lost"


class LeadSource(str, Enum):
    CHAT_WIDGET = "chat_widget"
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    MANUAL = "manual"
    API = "api"
    # Phase 2 sources
    WEBSITE_FORM = "website_form"
    INBOUND_CALL = "inbound_call"
    REFERRAL = "referral"
    SOCIAL_MEDIA = "social_media"
    GOOGLE_AD = "google_ad"
    META_AD = "meta_ad"
    ORGANIC_SEARCH = "organic_search"


_VALID_TRANSITIONS: dict[LeadStatus, set[LeadStatus]] = {
    LeadStatus.NEW: {LeadStatus.QUALIFYING, LeadStatus.DISQUALIFIED},
    LeadStatus.QUALIFYING: {LeadStatus.QUALIFIED, LeadStatus.DISQUALIFIED},
    LeadStatus.QUALIFIED: {LeadStatus.CONTACTED, LeadStatus.LOST},
    LeadStatus.CONTACTED: {LeadStatus.CONVERTED, LeadStatus.LOST, LeadStatus.QUALIFIED},
    LeadStatus.DISQUALIFIED: set(),
    LeadStatus.CONVERTED: set(),
    LeadStatus.LOST: {LeadStatus.QUALIFYING},  # can be revived
}


@dataclass(slots=True)
class Lead:
    """
    A potential customer captured by an agent, e.g. via the construction
    marketplace's quotation-collection flow or ChooseAgain's waitlist.
    The qualification state machine is intentionally generic - what
    "qualified" *means* is determined by agent-specific use-case logic
    (e.g. Apna Mestri's quotation-criteria checks) which calls
    transition_to() here, keeping the state machine itself reusable.
    """

    id: LeadId
    tenant_id: TenantId
    agent_id: AgentId
    status: LeadStatus
    source: LeadSource
    contact_name: str | None
    contact_email: str | None
    contact_phone: str | None
    notes: str
    qualification_data: dict
    created_at: datetime
    updated_at: datetime
    source_conversation_id: ConversationId | None = None
    assigned_to_user_id: str | None = None
    tags: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.contact_email and not self.contact_phone:
            raise InvariantViolationError("Lead must have at least an email or a phone number.")

    @staticmethod
    def create(
        tenant_id: TenantId,
        agent_id: AgentId,
        source: LeadSource,
        contact_name: str | None = None,
        contact_email: str | None = None,
        contact_phone: str | None = None,
        source_conversation_id: ConversationId | None = None,
    ) -> "Lead":
        now = datetime.now(timezone.utc)
        return Lead(
            id=LeadId.generate(),
            tenant_id=tenant_id,
            agent_id=agent_id,
            status=LeadStatus.NEW,
            source=source,
            contact_name=contact_name,
            contact_email=contact_email,
            contact_phone=contact_phone,
            notes="",
            qualification_data={},
            created_at=now,
            updated_at=now,
            source_conversation_id=source_conversation_id,
        )

    def transition_to(self, new_status: LeadStatus) -> None:
        allowed = _VALID_TRANSITIONS[self.status]
        if new_status not in allowed:
            raise InvalidStateTransitionError("Lead", self.status.value, new_status.value)
        self.status = new_status
        self.updated_at = datetime.now(timezone.utc)

    def add_qualification_field(self, key: str, value) -> None:
        self.qualification_data[key] = value
        self.updated_at = datetime.now(timezone.utc)

    def add_note(self, note: str) -> None:
        timestamp = datetime.now(timezone.utc).isoformat()
        self.notes = f"{self.notes}\n[{timestamp}] {note}".strip()
        self.updated_at = datetime.now(timezone.utc)

    def add_tag(self, tag: str) -> None:
        if tag not in self.tags:
            self.tags.append(tag)
            self.updated_at = datetime.now(timezone.utc)

    def assign_to(self, user_id: str) -> None:
        self.assigned_to_user_id = user_id
        self.updated_at = datetime.now(timezone.utc)
