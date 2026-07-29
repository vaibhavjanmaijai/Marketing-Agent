from __future__ import annotations
from fastapi import APIRouter, Depends, Query
from src.application.use_cases.qualification.qualification_use_cases import (
    QualifyLeadUseCase, BulkQualifyLeadsUseCase,
    QualifyLeadRequestDTO, BulkQualifyRequestDTO,
)
from src.domain.entities import User
from src.presentation.api.v1.dependencies.container import get_llm_provider_factory
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.tenant_scope import require_tenant_scoped_user

router = APIRouter(prefix="/qualification", tags=["Agent 5 — Lead Qualification AI"])


@router.post("/leads/{lead_id}/qualify", summary="AI-qualify a single lead")
async def qualify_lead(
    lead_id: str,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
):
    """
    Analyzes the lead, assigns a confidence score, detects spam,
    and routes to the correct team (sales/support/vendor_team/architect_team).
    Updates lead status automatically: QUALIFIED (≥0.7), QUALIFYING (<0.7), DISQUALIFIED (spam).
    """
    uc = QualifyLeadUseCase(repos.lead_repo, repos.agent_repo, get_llm_provider_factory())
    return await uc.execute(QualifyLeadRequestDTO(tenant_id=current_user.tenant_id.value, lead_id=lead_id))


@router.post("/leads/bulk-qualify", summary="Qualify all new leads in batch")
async def bulk_qualify(
    status_filter: str = Query(default="new"),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
):
    """Qualifies up to `limit` leads with the given status. Runs all in sequence."""
    qualify_uc = QualifyLeadUseCase(repos.lead_repo, repos.agent_repo, get_llm_provider_factory())
    bulk_uc = BulkQualifyLeadsUseCase(qualify_uc, repos.lead_repo)
    return await bulk_uc.execute(BulkQualifyRequestDTO(
        tenant_id=current_user.tenant_id.value,
        status_filter=status_filter, limit=limit,
    ))
