from __future__ import annotations

from src.application.dto.lead_dto import (
    CaptureLeadRequestDTO,
    LeadDTO,
    ListLeadsRequestDTO,
    UpdateLeadStatusRequestDTO,
)
from src.domain.entities import AnalyticsEvent, AnalyticsEventType, Lead, User
from src.domain.exceptions import EntityNotFoundError, InvariantViolationError
from src.domain.repositories import AgentRepository, AnalyticsRepository, LeadRepository
from src.domain.value_objects import AgentId, LeadId, TenantId


def _to_dto(lead: Lead) -> LeadDTO:
    return LeadDTO(
        id=lead.id.value,
        tenant_id=lead.tenant_id.value,
        agent_id=lead.agent_id.value,
        status=lead.status,
        source=lead.source,
        contact_name=lead.contact_name,
        contact_email=lead.contact_email,
        contact_phone=lead.contact_phone,
        qualification_data=dict(lead.qualification_data),
        tags=list(lead.tags),
        created_at=lead.created_at.isoformat(),
    )


class CaptureLeadUseCase:
    """
    Creates a new lead, typically invoked either directly via POST /lead
    or as a side effect of the chat agent calling its create_lead tool
    mid-conversation. De-duplicates against an existing lead for the same
    contact within the same agent, reinforcing/updating it instead of
    creating noise - this matters a lot for a chat-driven CRM where the
    same visitor might trigger the capture flow multiple times across
    several messages.
    """

    def __init__(
        self,
        lead_repo: LeadRepository,
        agent_repo: AgentRepository,
        analytics_repo: AnalyticsRepository,
    ) -> None:
        self._leads = lead_repo
        self._agents = agent_repo
        self._analytics = analytics_repo

    async def execute(self, request: CaptureLeadRequestDTO) -> LeadDTO:
        tenant_id = TenantId(request.tenant_id)
        agent = await self._agents.get_by_slug(request.agent_slug, tenant_id)
        if agent is None:
            raise EntityNotFoundError("Agent", request.agent_slug)

        if not request.contact_email and not request.contact_phone:
            raise InvariantViolationError("Lead capture requires an email or phone number.")

        duplicate = await self._leads.find_duplicate(
            tenant_id, agent.id, request.contact_email, request.contact_phone
        )
        if duplicate is not None:
            for key, value in request.qualification_data.items():
                duplicate.add_qualification_field(key, value)
            if request.contact_name and not duplicate.contact_name:
                duplicate.contact_name = request.contact_name
            await self._leads.save(duplicate)
            return _to_dto(duplicate)

        from src.domain.value_objects import ConversationId

        lead = Lead.create(
            tenant_id=tenant_id,
            agent_id=agent.id,
            source=request.source,
            contact_name=request.contact_name,
            contact_email=request.contact_email,
            contact_phone=request.contact_phone,
            source_conversation_id=(
                ConversationId(request.source_conversation_id) if request.source_conversation_id else None
            ),
        )
        for key, value in request.qualification_data.items():
            lead.add_qualification_field(key, value)
        await self._leads.save(lead)

        await self._analytics.record(
            AnalyticsEvent.create(
                tenant_id, AnalyticsEventType.LEAD_CAPTURED, agent_id=agent.id,
                properties={"source": request.source.value},
            )
        )
        return _to_dto(lead)


class UpdateLeadStatusUseCase:
    """
    Drives the lead through its qualification state machine. RBAC: only
    roles with lead.manage are allowed (TENANT_VIEWER, for example, can
    view but not mutate - enforced via User.require()).
    """

    def __init__(self, lead_repo: LeadRepository, analytics_repo: AnalyticsRepository) -> None:
        self._leads = lead_repo
        self._analytics = analytics_repo

    async def execute(self, request: UpdateLeadStatusRequestDTO, acting_user: User) -> LeadDTO:
        acting_user.require("lead.manage", "lead")
        tenant_id = TenantId(request.tenant_id)
        if not acting_user.belongs_to_tenant(tenant_id):
            from src.domain.exceptions import TenantIsolationViolationError

            raise TenantIsolationViolationError(
                str(acting_user.tenant_id), request.tenant_id, "lead"
            )

        lead = await self._leads.get_by_id(LeadId(request.lead_id), tenant_id)
        if lead is None:
            raise EntityNotFoundError("Lead", request.lead_id)

        lead.transition_to(request.new_status)
        if request.note:
            lead.add_note(request.note)
        await self._leads.save(lead)

        if request.new_status.value == "qualified":
            await self._analytics.record(
                AnalyticsEvent.create(tenant_id, AnalyticsEventType.LEAD_QUALIFIED, agent_id=lead.agent_id)
            )
        return _to_dto(lead)


class ListLeadsUseCase:

    def __init__(self, lead_repo: LeadRepository) -> None:
        self._leads = lead_repo

    async def execute(self, request: ListLeadsRequestDTO, acting_user: User) -> list[LeadDTO]:
        acting_user.require("lead.view", "lead")
        tenant_id = TenantId(request.tenant_id)
        if not acting_user.belongs_to_tenant(tenant_id):
            from src.domain.exceptions import TenantIsolationViolationError

            raise TenantIsolationViolationError(
                str(acting_user.tenant_id), request.tenant_id, "lead"
            )

        agent_id = AgentId(request.agent_id) if request.agent_id else None
        leads = await self._leads.list_by_tenant(
            tenant_id, agent_id=agent_id, status=request.status,
            limit=request.limit, offset=request.offset,
        )
        return [_to_dto(l) for l in leads]
