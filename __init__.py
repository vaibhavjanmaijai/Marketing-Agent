from __future__ import annotations

from dataclasses import dataclass

from src.domain.entities import DocumentIndexStatus, DocumentSourceType
from src.domain.value_objects import KnowledgeDomain


@dataclass(frozen=True, slots=True)
class UploadKnowledgeDocumentRequestDTO:
    tenant_id: str
    agent_slug: str
    title: str
    source_type: DocumentSourceType
    domain: KnowledgeDomain
    raw_content: str
    source_url: str | None = None


@dataclass(frozen=True, slots=True)
class KnowledgeDocumentDTO:
    id: str
    title: str
    source_type: DocumentSourceType
    domain: KnowledgeDomain
    index_status: DocumentIndexStatus
    chunk_count: int
    created_at: str


@dataclass(frozen=True, slots=True)
class DeleteKnowledgeDocumentRequestDTO:
    tenant_id: str
    document_id: str
