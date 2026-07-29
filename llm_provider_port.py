from __future__ import annotations

from src.application.dto.messaging_automation_dto import (
    EmailTemplate,
    SendFollowUpEmailRequestDTO,
    SendFollowUpEmailResultDTO,
)
from src.application.interfaces import EmailMessage, EmailSenderPort
from src.domain.entities import AnalyticsEvent, AnalyticsEventType, User
from src.domain.exceptions import EntityNotFoundError, InvariantViolationError
from src.domain.repositories import AgentRepository, AnalyticsRepository, LeadRepository
from src.domain.value_objects import LeadId, TenantId

_TEMPLATES = {
    EmailTemplate.LEAD_FOLLOW_UP: (
        "Following up on your enquiry",
        "Hi {name},\n\nThanks for reaching out to {company}. We wanted to follow up on your "
        "recent enquiry - one of our team members will be in touch shortly to help you "
        "move forward.\n\nBest,\n{company} Team",
    ),
    EmailTemplate.WELCOME: (
        "Welcome to {company}",
        "Hi {name},\n\nWelcome aboard! We're glad to have you with {company}. "
        "If you have any questions, just reply to this email.\n\nBest,\n{company} Team",
    ),
    EmailTemplate.QUOTATION_READY: (
        "Your quotation is ready",
        "Hi {name},\n\nYour quotation from {company} is ready for review. "
        "Our team will reach out with the full details shortly.\n\nBest,\n{company} Team",
    ),
}


class SendFollowUpEmailUseCase:
    """
    Sends a templated (or custom) follow-up email to a captured lead.
    Templates are filled with {name}/{company} placeholders rather than
    going through the LLM - transactional/follow-up emails benefit from
    being predictable and fast, not generated; GenerateContentUseCase
    (LLM-backed) remains the right tool for marketing copy/blog content.
    """

    def __init__(
        self,
        lead_repo: LeadRepository,
        agent_repo: AgentRepository,
        email_sender: EmailSenderPort,
        analytics_repo: AnalyticsRepository,
    ) -> None:
        self._leads = lead_repo
        self._agents = agent_repo
        self._email_sender = email_sender
        self._analytics = analytics_repo

    async def execute(self, request: SendFollowUpEmailRequestDTO, acting_user: User) -> SendFollowUpEmailResultDTO:
        acting_user.require("lead.manage", "email")
        tenant_id = TenantId(request.tenant_id)
        if not acting_user.belongs_to_tenant(tenant_id):
            from src.domain.exceptions import TenantIsolationViolationError

            raise TenantIsolationViolationError(str(acting_user.tenant_id), request.tenant_id, "email")

        agent = await self._agents.get_by_slug(request.agent_slug, tenant_id)
        if agent is None:
            raise EntityNotFoundError("Agent", request.agent_slug)

        lead = await self._leads.get_by_id(LeadId(request.lead_id), tenant_id)
        if lead is None:
            raise EntityNotFoundError("Lead", request.lead_id)
        if not lead.contact_email:
            raise InvariantViolationError("Lead has no email address on file.")

        if request.template == EmailTemplate.CUSTOM:
            if not request.custom_subject or not request.custom_body:
                raise InvariantViolationError("Custom template requires both subject and body.")
            subject, body_template = request.custom_subject, request.custom_body
        else:
            subject, body_template = _TEMPLATES[request.template]

        name = lead.contact_name or "there"
        company = agent.personality.name
        body = body_template.format(name=name, company=company)
        subject = subject.format(name=name, company=company)

        result = await self._email_sender.send(EmailMessage(
            to_email=lead.contact_email,
            subject=subject,
            html_body=body.replace("\n", "<br>"),
            text_body=body,
            from_name=company,
        ))

        if result.success:
            lead.add_note(f"Follow-up email sent: {request.template.value}")
            await self._leads.save(lead)
            await self._analytics.record(
                AnalyticsEvent.create(
                    tenant_id, AnalyticsEventType.EMAIL_SENT, agent_id=agent.id,
                    properties={"template": request.template.value, "lead_id": lead.id.value},
                )
            )

        return SendFollowUpEmailResultDTO(
            success=result.success, provider_message_id=result.provider_message_id, error=result.error,
        )
