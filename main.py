from __future__ import annotations

from fastapi import APIRouter, Depends

from src.domain.entities import User
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.tenant_scope import require_tenant_scoped_user
from pydantic import BaseModel

router = APIRouter(prefix="/agents", tags=["Agents"])


class AgentSummarySchema(BaseModel):
    id: str
    name: str
    slug: str
    status: str
    model_provider: str
    model_name: str


@router.get("", response_model=list[AgentSummarySchema], summary="List agents for the current tenant")
async def list_agents(
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> list[AgentSummarySchema]:
    """
    Deliberately has no dedicated use case: this is a direct, read-only
    pass-through to AgentRepository.list_by_tenant with no business rule
    beyond RBAC (enforced by require_tenant_scoped_user) - introducing a
    ListAgentsUseCase wrapper here would add a layer of indirection with
    no actual logic in it. Compare to ListKnowledgeDocumentsUseCase, which
    earns its existence by enforcing knowledge.upload RBAC and resolving
    agent_slug -> agent_id; this route has neither concern beyond what
    require_tenant_scoped_user already provides.
    """
    agents = await repos.agent_repo.list_by_tenant(current_user.tenant_id)
    return [
        AgentSummarySchema(
            id=a.id.value, name=a.name, slug=a.slug, status=a.status.value,
            model_provider=a.model_config_.provider.value, model_name=a.model_config_.model_name,
        )
        for a in agents
    ]
