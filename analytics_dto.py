from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class EmailTemplate(str, Enum):
    LEAD_FOLLOW_UP = "lead_follow_up"
    WELCOME = "welcome"
    QUOTATION_READY = "quotation_ready"
    CUSTOM = "custom"


@dataclass(frozen=True, slots=True)
class SendFollowUpEmailRequestDTO:
    tenant_id: str
    agent_slug: str
    lead_id: str
    template: EmailTemplate
    custom_subject: str = ""
    custom_body: str = ""


@dataclass(frozen=True, slots=True)
class SendFollowUpEmailResultDTO:
    success: bool
    provider_message_id: str | None
    error: str | None = None


class WhatsAppTemplate(str, Enum):
    LEAD_FOLLOW_UP = "lead_follow_up"
    APPOINTMENT_REMINDER = "appointment_reminder"
    CUSTOM = "custom"


@dataclass(frozen=True, slots=True)
class SendWhatsAppFollowUpRequestDTO:
    tenant_id: str
    agent_slug: str
    lead_id: str
    template: WhatsAppTemplate
    custom_body: str = ""
    template_params: dict = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SendWhatsAppFollowUpResultDTO:
    success: bool
    provider_message_id: str | None
    error: str | None = None
