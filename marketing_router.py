from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.application.dto.lead_dto import (
    CaptureLeadRequestDTO,
    ListLeadsRequestDTO,
    UpdateLeadStatusRequestDTO,
)
from src.application.use_cases.lead.lead_use_cases import (
    CaptureLeadUseCase,
    ListLeadsUseCase,
    UpdateLeadStatusUseCase,
)
from src.domain.entities import ApiKey, ApiKeyScope, LeadStatus, User
from src.presentation.api.schemas import (
    CaptureLeadRequestSchema,
    LeadResponseSchema,
    UpdateLeadStatusRequestSchema,
)
from src.presentation.api.v1.dependencies.api_key_auth import require_scope
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.tenant_scope import require_tenant_scoped_user

router = APIRouter(prefix="/lead", tags=["Leads / CRM"])


def _to_response(dto) -> LeadResponseSchema:
    return LeadResponseSchema(
        id=dto.id, tenant_id=dto.tenant_id, agent_id=dto.agent_id, status=dto.status,
        source=dto.source, contact_name=dto.contact_name, contact_email=dto.contact_email,
        contact_phone=dto.contact_phone, qualification_data=dto.qualification_data,
        tags=dto.tags, created_at=dto.created_at,
    )


@router.post(
    "", response_model=LeadResponseSchema, status_code=201,
    summary="Capture a new lead (used by the chat widget, WhatsApp, or any client integration)",
)
async def capture_lead(
    payload: CaptureLeadRequestSchema,
    api_key: ApiKey = Depends(require_scope(ApiKeyScope.LEAD_WRITE)),
    repos=Depends(get_repositories),
) -> LeadResponseSchema:
    use_case = CaptureLeadUseCase(repos.lead_repo, repos.agent_repo, repos.analytics_repo)
    result = await use_case.execute(CaptureLeadRequestDTO(
        tenant_id=api_key.tenant_id.value, agent_slug=payload.agent_slug, source=payload.source,
        contact_name=payload.contact_name, contact_email=payload.contact_email,
        contact_phone=payload.contact_phone, source_conversation_id=payload.source_conversation_id,
        qualification_data=payload.qualification_data,
    ))
    return _to_response(result)


@router.get("", response_model=list[LeadResponseSchema], summary="List leads for the current tenant")
async def list_leads(
    agent_id: str | None = Query(default=None),
    status_filter: LeadStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> list[LeadResponseSchema]:
    use_case = ListLeadsUseCase(repos.lead_repo)
    results = await use_case.execute(
        ListLeadsRequestDTO(
            tenant_id=current_user.tenant_id.value, agent_id=agent_id,
            status=status_filter, limit=limit, offset=offset,
        ),
        acting_user=current_user,
    )
    return [_to_response(r) for r in results]


@router.patch("/{lead_id}/status", response_model=LeadResponseSchema, summary="Update a lead's qualification status")
async def update_lead_status(
    lead_id: str,
    payload: UpdateLeadStatusRequestSchema,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> LeadResponseSchema:
    use_case = UpdateLeadStatusUseCase(repos.lead_repo, repos.analytics_repo)
    result = await use_case.execute(
        UpdateLeadStatusRequestDTO(
            tenant_id=current_user.tenant_id.value, lead_id=lead_id,
            new_status=payload.new_status, note=payload.note,
        ),
        acting_user=current_user,
    )
    return _to_response(result)
