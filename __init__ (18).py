from __future__ import annotations

from src.application.dto.messaging_automation_dto import (
    SendWhatsAppFollowUpRequestDTO,
    SendWhatsAppFollowUpResultDTO,
    WhatsAppTemplate,
)
from src.application.interfaces import WhatsAppMessage, WhatsAppSenderPort
from src.domain.entities import AnalyticsEvent, AnalyticsEventType, User
from src.domain.exceptions import EntityNotFoundError, InvariantViolationError
from src.domain.repositories import AgentRepository, AnalyticsRepository, LeadRepository
from src.domain.value_objects import LeadId, TenantId

_TEMPLATE_BODIES = {
    WhatsAppTemplate.LEAD_FOLLOW_UP: (
        "Hi {name}! This is {company}. Thanks for reaching out - we wanted to follow up "
        "on your enquiry. Reply here anytime and our team will assist you."
    ),
    WhatsAppTemplate.APPOINTMENT_REMINDER: (
        "Hi {name}, this is a reminder from {company} about your upcoming appointment. "
        "Reply to confirm or reschedule."
    ),
}


class SendWhatsAppFollowUpUseCase:
    """
    Sends a templated WhatsApp follow-up to a lead. Mirrors
    SendFollowUpEmailUseCase's structure deliberately - both are
    transactional follow-up channels with the same lead-lookup, template-
    fill, send, and audit/analytics pattern. WhatsApp Business API
    requires approved message templates outside the 24h customer-service
    window in production; that constraint is represented by `template`
    being a controlled enum (CUSTOM is only valid as a freeform reply
    inside an active session, which the real WhatsAppSenderPort adapter
    is responsible for enforcing against the provider's rules).
    """

    def __init__(
        self,
        lead_repo: LeadRepository,
        agent_repo: AgentRepository,
        whatsapp_sender: WhatsAppSenderPort,
        analytics_repo: AnalyticsRepository,
    ) -> None:
        self._leads = lead_repo
        self._agents = agent_repo
        self._whatsapp_sender = whatsapp_sender
        self._analytics = analytics_repo

    async def execute(
        self, request: SendWhatsAppFollowUpRequestDTO, acting_user: User
    ) -> SendWhatsAppFollowUpResultDTO:
        acting_user.require("lead.manage", "whatsapp")
        tenant_id = TenantId(request.tenant_id)
        if not acting_user.belongs_to_tenant(tenant_id):
            from src.domain.exceptions import TenantIsolationViolationError

            raise TenantIsolationViolationError(str(acting_user.tenant_id), request.tenant_id, "whatsapp")

        agent = await self._agents.get_by_slug(request.agent_slug, tenant_id)
        if agent is None:
            raise EntityNotFoundError("Agent", request.agent_slug)

        lead = await self._leads.get_by_id(LeadId(request.lead_id), tenant_id)
        if lead is None:
            raise EntityNotFoundError("Lead", request.lead_id)
        if not lead.contact_phone:
            raise InvariantViolationError("Lead has no phone number on file.")

        if request.template == WhatsAppTemplate.CUSTOM:
            if not request.custom_body:
                raise InvariantViolationError("Custom template requires a body.")
            body = request.custom_body
            template_name = None
        else:
            name = lead.contact_name or "there"
            body = _TEMPLATE_BODIES[request.template].format(name=name, company=agent.personality.name)
            template_name = request.template.value

        result = await self._whatsapp_sender.send(WhatsAppMessage(
            to_phone=lead.contact_phone,
            template_name=template_name,
            body=body,
            template_params=request.template_params,
        ))

        if result.success:
            lead.add_note(f"WhatsApp follow-up sent: {request.template.value}")
            await self._leads.save(lead)
            await self._analytics.record(
                AnalyticsEvent.create(
                    tenant_id, AnalyticsEventType.WHATSAPP_SENT, agent_id=agent.id,
                    properties={"template": request.template.value, "lead_id": lead.id.value},
                )
            )

        return SendWhatsAppFollowUpResultDTO(
            success=result.success, provider_message_id=result.provider_message_id, error=result.error,
        )
