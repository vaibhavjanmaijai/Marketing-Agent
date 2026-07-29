from __future__ import annotations

import asyncio
import math

from src.application.interfaces import VectorRecord, VectorSearchHit, VectorStorePort
from src.domain.value_objects import AgentId, TenantId


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class InMemoryVectorStore(VectorStorePort):
    """
    Real cosine-similarity vector search over an in-process list - this is
    not a stub that returns canned results, it actually performs nearest-
    neighbor search, just without Pinecone's scale/persistence. This
    matters because RAG-quality bugs (wrong top_k, bad filtering, score
    threshold logic) are caught here, in tests, rather than only being
    discoverable once Pinecone is wired up.
    """

    def __init__(self) -> None:
        self._records: list[VectorRecord] = []
        self._lock = asyncio.Lock()

    async def upsert(self, records: list[VectorRecord]) -> None:
        async with self._lock:
            existing_ids = {r.vector_id for r in records}
            self._records = [r for r in self._records if r.vector_id not in existing_ids]
            self._records.extend(records)

    async def query(
        self,
        tenant_id: TenantId,
        agent_id: AgentId,
        query_embedding: list[float],
        top_k: int = 5,
        score_threshold: float = 0.0,
        metadata_filter: dict | None = None,
    ) -> list[VectorSearchHit]:
        scored: list[tuple[float, VectorRecord]] = []
        for record in self._records:
            # Hard tenant + agent isolation - mirrors the metadata filter
            # that MUST be applied in the real Pinecone adapter.
            if record.tenant_id != tenant_id or record.agent_id != agent_id:
                continue
            if metadata_filter:
                if not all(record.metadata.get(k) == v for k, v in metadata_filter.items()):
                    continue
            score = _cosine_similarity(query_embedding, record.embedding)
            if score >= score_threshold:
                scored.append((score, record))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            VectorSearchHit(vector_id=r.vector_id, text=r.text, score=score, metadata=r.metadata)
            for score, r in scored[:top_k]
        ]

    async def delete_by_ids(self, tenant_id: TenantId, agent_id: AgentId, vector_ids: list[str]) -> None:
        async with self._lock:
            ids_set = set(vector_ids)
            self._records = [
                r
                for r in self._records
                if not (
                    r.vector_id in ids_set and r.tenant_id == tenant_id and r.agent_id == agent_id
                )
            ]

    async def delete_all_for_agent(self, tenant_id: TenantId, agent_id: AgentId) -> None:
        async with self._lock:
            self._records = [
                r
                for r in self._records
                if not (r.tenant_id == tenant_id and r.agent_id == agent_id)
            ]
