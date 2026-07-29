from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from src.application.dto.support_dto import (
    CreateSupportTicketRequestDTO,
    ListTicketsRequestDTO,
)
from src.application.use_cases.support.support_use_cases import (
    HandleSupportChatUseCase,
    ListSupportTicketsUseCase,
    ResolveTicketUseCase,
)
from src.domain.entities import User
from src.infrastructure.persistence.in_memory.support_ticket_repository import InMemorySupportTicketRepository
from src.presentation.api.v1.dependencies.container import (
    get_cache, get_id_generator, get_injection_guard,
    get_llm_provider_factory, get_prompt_assembler, get_vector_store,
)
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.tenant_scope import require_tenant_scoped_user

router = APIRouter(prefix="/support", tags=["Agent 2 — Customer Support AI"])

_ticket_store = InMemorySupportTicketRepository()  # replaced by Postgres adapter in production


class SupportChatRequest(BaseModel):
    agent_slug: str = Field(default="apna-mestri-support")
    external_user_identifier: str
    message: str = Field(..., min_length=1, max_length=5000)
    contact_phone: str | None = None
    contact_email: str | None = None
    channel: str = Field(default="api")
    conversation_id: str | None = None


class ResolveTicketRequest(BaseModel):
    resolution: str = Field(..., min_length=1)


@router.post("/chat", summary="Send a message to the Customer Support AI")
async def support_chat(
    payload: SupportChatRequest,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
):
    """
    Handles customer support messages. Automatically:
    - Detects escalation triggers (fraud, legal, injury, manager requests)
    - Creates/updates a support ticket
    - Routes through the Customer Support AI
    - Returns reply + ticket ID + suggested next actions
    """
    use_case = HandleSupportChatUseCase(
        ticket_repo=_ticket_store,
        tenant_repo=repos.tenant_repo,
        agent_repo=repos.agent_repo,
        conversation_repo=repos.conversation_repo,
        analytics_repo=repos.analytics_repo,
        llm_factory=get_llm_provider_factory(),
        vector_store=get_vector_store(),
        cache=get_cache(),
        id_generator=get_id_generator(),
        prompt_assembler=get_prompt_assembler(),
        injection_guard=get_injection_guard(),
    )
    return await use_case.execute(CreateSupportTicketRequestDTO(
        tenant_id=current_user.tenant_id.value,
        agent_slug=payload.agent_slug,
        external_user_identifier=payload.external_user_identifier,
        message=payload.message,
        contact_phone=payload.contact_phone,
        contact_email=payload.contact_email,
        channel=payload.channel,
        conversation_id=payload.conversation_id,
    ))


@router.get("/tickets", summary="List support tickets")
async def list_tickets(
    status: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    escalated_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_tenant_scoped_user),
):
    use_case = ListSupportTicketsUseCase(_ticket_store)
    return await use_case.execute(ListTicketsRequestDTO(
        tenant_id=current_user.tenant_id.value,
        status=status, priority=priority,
        escalated_only=escalated_only, limit=limit, offset=offset,
    ))


@router.patch("/tickets/{ticket_id}/resolve", summary="Resolve a support ticket")
async def resolve_ticket(
    ticket_id: str,
    payload: ResolveTicketRequest,
    current_user: User = Depends(require_tenant_scoped_user),
):
    use_case = ResolveTicketUseCase(_ticket_store)
    return await use_case.execute(
        current_user.tenant_id.value, ticket_id, payload.resolution
    )
