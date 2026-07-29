from __future__ import annotations

from abc import ABC, abstractmethod

from src.domain.entities import LongTermMemoryItem, MemoryType
from src.domain.value_objects import AgentId, TenantId


class MemoryRepository(ABC):
    """
    Structured-store side of long-term memory (Postgres). Semantic
    retrieval over the same logical memory items happens via the separate
    VectorStorePort (Pinecone) - the application layer's memory use cases
    coordinate both: write here for structured key/value + audit, and to
    the vector store for embeddings used in semantic recall.
    """

    @abstractmethod
    async def save(self, item: LongTermMemoryItem) -> None: ...

    @abstractmethod
    async def get_by_key(
        self,
        tenant_id: TenantId,
        agent_id: AgentId,
        external_user_identifier: str,
        key: str,
    ) -> LongTermMemoryItem | None: ...

    @abstractmethod
    async def list_for_user(
        self,
        tenant_id: TenantId,
        agent_id: AgentId,
        external_user_identifier: str,
        memory_type: MemoryType | None = None,
    ) -> list[LongTermMemoryItem]: ...

    @abstractmethod
    async def delete(self, tenant_id: TenantId, memory_id: str) -> None: ...
