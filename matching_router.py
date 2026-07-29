from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.application.dto.knowledge_dto import (
    DeleteKnowledgeDocumentRequestDTO,
    UploadKnowledgeDocumentRequestDTO,
)
from src.application.use_cases.knowledge.knowledge_use_cases import (
    DeleteKnowledgeDocumentUseCase,
    ListKnowledgeDocumentsUseCase,
    UploadKnowledgeDocumentUseCase,
)
from src.domain.entities import User
from src.presentation.api.schemas import (
    KnowledgeDocumentResponseSchema,
    UploadKnowledgeDocumentRequestSchema,
)
from src.presentation.api.v1.dependencies.container import get_llm_provider_factory, get_vector_store
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.tenant_scope import require_tenant_scoped_user

router = APIRouter(prefix="/knowledge", tags=["Knowledge Base"])


def _to_response(dto) -> KnowledgeDocumentResponseSchema:
    return KnowledgeDocumentResponseSchema(
        id=dto.id, title=dto.title, source_type=dto.source_type, domain=dto.domain,
        index_status=dto.index_status, chunk_count=dto.chunk_count, created_at=dto.created_at,
    )


@router.post(
    "", response_model=KnowledgeDocumentResponseSchema, status_code=201,
    summary="Upload and index a knowledge base document (runs the full chunk -> embed -> index pipeline)",
)
async def upload_document(
    payload: UploadKnowledgeDocumentRequestSchema,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> KnowledgeDocumentResponseSchema:
    use_case = UploadKnowledgeDocumentUseCase(
        repos.knowledge_repo, repos.agent_repo, repos.tenant_repo,
        get_vector_store(), get_llm_provider_factory(), repos.audit_repo,
    )
    result = await use_case.execute(
        UploadKnowledgeDocumentRequestDTO(
            tenant_id=current_user.tenant_id.value, agent_slug=payload.agent_slug,
            title=payload.title, source_type=payload.source_type, domain=payload.domain,
            raw_content=payload.raw_content, source_url=payload.source_url,
        ),
        acting_user=current_user,
    )
    return _to_response(result)


@router.get("", response_model=list[KnowledgeDocumentResponseSchema], summary="List knowledge base documents for one agent")
async def list_documents(
    agent_slug: str = Query(...),
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> list[KnowledgeDocumentResponseSchema]:
    use_case = ListKnowledgeDocumentsUseCase(repos.knowledge_repo, repos.agent_repo)
    results = await use_case.execute(current_user.tenant_id.value, agent_slug, current_user)
    return [_to_response(r) for r in results]


@router.delete("/{document_id}", status_code=204, summary="Delete a knowledge base document and its indexed vectors")
async def delete_document(
    document_id: str,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> None:
    use_case = DeleteKnowledgeDocumentUseCase(repos.knowledge_repo, get_vector_store(), repos.audit_repo)
    await use_case.execute(
        DeleteKnowledgeDocumentRequestDTO(tenant_id=current_user.tenant_id.value, document_id=document_id),
        acting_user=current_user,
    )
