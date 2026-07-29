from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from src.domain.exceptions import InvariantViolationError
from src.domain.value_objects import AgentId, DocumentId, KnowledgeDomain, TenantId


class DocumentSourceType(str, Enum):
    PDF = "pdf"
    TEXT = "text"
    FAQ_ENTRY = "faq_entry"
    URL = "url"
    MANUAL_ENTRY = "manual_entry"


class DocumentIndexStatus(str, Enum):
    PENDING = "pending"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    INDEXED = "indexed"
    FAILED = "failed"


@dataclass(slots=True)
class KnowledgeDocument:
    """
    A single source document in a tenant+agent's knowledge base. The
    document itself is stored in Postgres (or object storage for the raw
    file) with metadata here; chunk_ids tracks which Pinecone vector ids
    were produced from it, so re-indexing or deletion can cleanly remove
    every vector tied to a deleted source document - no orphaned vectors
    quietly degrading or leaking into another tenant's retrieval.
    """

    id: DocumentId
    tenant_id: TenantId
    agent_id: AgentId
    title: str
    source_type: DocumentSourceType
    domain: KnowledgeDomain
    raw_content: str
    index_status: DocumentIndexStatus
    created_at: datetime
    updated_at: datetime
    chunk_ids: list[str] = field(default_factory=list)
    source_url: str | None = None
    file_storage_key: str | None = None
    indexing_error: str | None = None
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise InvariantViolationError("KnowledgeDocument.title cannot be empty.")
        if not self.raw_content.strip():
            raise InvariantViolationError("KnowledgeDocument.raw_content cannot be empty.")

    @staticmethod
    def create(
        tenant_id: TenantId,
        agent_id: AgentId,
        title: str,
        source_type: DocumentSourceType,
        domain: KnowledgeDomain,
        raw_content: str,
        source_url: str | None = None,
        file_storage_key: str | None = None,
    ) -> "KnowledgeDocument":
        now = datetime.now(timezone.utc)
        return KnowledgeDocument(
            id=DocumentId.generate(),
            tenant_id=tenant_id,
            agent_id=agent_id,
            title=title,
            source_type=source_type,
            domain=domain,
            raw_content=raw_content,
            index_status=DocumentIndexStatus.PENDING,
            created_at=now,
            updated_at=now,
            source_url=source_url,
            file_storage_key=file_storage_key,
        )

    def mark_chunking(self) -> None:
        self.index_status = DocumentIndexStatus.CHUNKING
        self.updated_at = datetime.now(timezone.utc)

    def mark_embedding(self) -> None:
        self.index_status = DocumentIndexStatus.EMBEDDING
        self.updated_at = datetime.now(timezone.utc)

    def mark_indexed(self, chunk_ids: list[str]) -> None:
        self.chunk_ids = chunk_ids
        self.index_status = DocumentIndexStatus.INDEXED
        self.indexing_error = None
        self.updated_at = datetime.now(timezone.utc)

    def mark_failed(self, error: str) -> None:
        self.index_status = DocumentIndexStatus.FAILED
        self.indexing_error = error
        self.updated_at = datetime.now(timezone.utc)

    @property
    def is_searchable(self) -> bool:
        return self.index_status == DocumentIndexStatus.INDEXED and bool(self.chunk_ids)
