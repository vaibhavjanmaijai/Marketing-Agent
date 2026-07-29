from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.application.dto.memory_dto import RecallMemoryRequestDTO, RememberFactRequestDTO
from src.application.use_cases.memory.memory_use_cases import (
    ForgetMemoryUseCase,
    RecallMemoryUseCase,
    RememberFactUseCase,
)
from src.domain.entities import ApiKeyScope, MemoryType
from src.presentation.api.schemas import MemoryItemResponseSchema, RememberFactRequestSchema
from src.presentation.api.v1.dependencies.api_key_auth import require_scope
from src.presentation.api.v1.dependencies.container import get_llm_provider_factory, get_vector_store
from src.presentation.api.v1.dependencies.db_session import get_repositories

router = APIRouter(prefix="/memory", tags=["Memory"])


def _to_response(dto) -> MemoryItemResponseSchema:
    return MemoryItemResponseSchema(
        id=dto.id, memory_type=dto.memory_type, key=dto.key, value=dto.value,
        confidence=dto.confidence, updated_at=dto.updated_at,
    )


@router.post(
    "", response_model=MemoryItemResponseSchema, status_code=201,
    summary="Save a durable fact about an end-user",
)
async def remember_fact(
    payload: RememberFactRequestSchema,
    api_key=Depends(require_scope(ApiKeyScope.CHAT)),
    repos=Depends(get_repositories),
) -> MemoryItemResponseSchema:
    use_case = RememberFactUseCase(
        repos.memory_repo, repos.agent_repo, get_vector_store(), get_llm_provider_factory(),
    )
    result = await use_case.execute(RememberFactRequestDTO(
        tenant_id=api_key.tenant_id.value, agent_slug=payload.agent_slug,
        external_user_identifier=payload.external_user_identifier,
        memory_type=payload.memory_type, key=payload.key, value=payload.value,
        confidence=payload.confidence, source_conversation_id=payload.source_conversation_id,
    ))
    return _to_response(result)


@router.get(
    "", response_model=list[MemoryItemResponseSchema],
    summary="Recall everything remembered about an end-user",
)
async def recall_memory(
    agent_slug: str = Query(...),
    external_user_identifier: str = Query(...),
    memory_type: MemoryType | None = Query(default=None),
    api_key=Depends(require_scope(ApiKeyScope.CHAT)),
    repos=Depends(get_repositories),
) -> list[MemoryItemResponseSchema]:
    use_case = RecallMemoryUseCase(repos.memory_repo, repos.agent_repo)
    results = await use_case.execute(RecallMemoryRequestDTO(
        tenant_id=api_key.tenant_id.value, agent_slug=agent_slug,
        external_user_identifier=external_user_identifier, memory_type=memory_type,
    ))
    return [_to_response(r) for r in results]


@router.delete("/{memory_id}", status_code=204, summary="Forget a specific memory item")
async def forget_memory(
    memory_id: str,
    agent_id: str = Query(...),
    api_key=Depends(require_scope(ApiKeyScope.CHAT)),
    repos=Depends(get_repositories),
) -> None:
    use_case = ForgetMemoryUseCase(repos.memory_repo, get_vector_store())
    await use_case.execute(api_key.tenant_id.value, memory_id, agent_id)
