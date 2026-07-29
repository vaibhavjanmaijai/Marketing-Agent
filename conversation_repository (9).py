"""
Pinecone-backed implementation of VectorStorePort.

VERIFICATION NOTE: requires the `pinecone-client` package (v5+, using the
`Pinecone` class API, not the deprecated `pinecone.init()` global-state
API from v2). Not installable in this sandbox (no network access).
Written against Pinecone's documented v5 Python SDK and reviewed by hand;
not executed. The interface contract (VectorStorePort) IS executed and
tested against InMemoryVectorStore, including the cross-tenant isolation
test in tests/unit/application/test_chat_orchestration.py - swapping this
adapter in requires no use-case changes by construction.
"""
from __future__ import annotations

from pinecone import Pinecone

from src.application.interfaces import VectorRecord, VectorSearchHit, VectorStorePort
from src.domain.value_objects import AgentId, TenantId

# Pinecone metadata filters require flat key/value pairs - tenant_id and
# agent_id are stored as plain metadata fields on every vector (in
# addition to whatever namespace strategy is chosen) so the same
# cross-tenant isolation guarantee InMemoryVectorStore enforces in tests
# is enforced here at the Pinecone query layer too. This is intentional
# defense in depth: even if a namespace were ever misconfigured, the
# metadata filter alone is sufficient to prevent cross-tenant leakage.
_TENANT_ID_KEY = "tenant_id"
_AGENT_ID_KEY = "agent_id"


class PineconeVectorStore(VectorStorePort):
    """
    Uses one shared Pinecone index for the whole platform, with every
    vector's tenant_id/agent_id stored as metadata and applied as a
    mandatory filter on every query - this is simpler to operate than
    per-tenant indexes (which would require dynamic index provisioning
    per signup, hitting Pinecone's per-project index-count limits at
    scale) while still providing hard isolation, since Pinecone evaluates
    metadata filters before similarity scoring, not after.
    """

    def __init__(self, pinecone_client: Pinecone, index_name: str) -> None:
        self._index = pinecone_client.Index(index_name)

    @staticmethod
    def from_api_key(api_key: str, index_name: str) -> "PineconeVectorStore":
        client = Pinecone(api_key=api_key)
        return PineconeVectorStore(client, index_name)

    async def upsert(self, records: list[VectorRecord]) -> None:
        if not records:
            return
        vectors = [
            {
                "id": record.vector_id,
                "values": record.embedding,
                "metadata": {
                    **record.metadata,
                    _TENANT_ID_KEY: record.tenant_id.value,
                    _AGENT_ID_KEY: record.agent_id.value,
                    # Pinecone metadata can't store the original chunk
                    # text query-side without a separate fetch unless we
                    # also store it as metadata - so the text itself rides
                    # along here, the same way InMemoryVectorStore keeps
                    # `text` directly on the record. Pinecone metadata
                    # values have a size limit (40KB per record total) -
                    # callers (the chunking utility) keep chunks well
                    # under that.
                    "text": record.text,
                },
            }
            for record in records
        ]
        # The Pinecone SDK's upsert is synchronous I/O under the hood in
        # the v5 client; run it in a thread to avoid blocking the asyncio
        # event loop, matching the async contract VectorStorePort requires.
        import asyncio

        await asyncio.to_thread(self._index.upsert, vectors=vectors)

    async def query(
        self,
        tenant_id: TenantId,
        agent_id: AgentId,
        query_embedding: list[float],
        top_k: int = 5,
        score_threshold: float = 0.0,
        metadata_filter: dict | None = None,
    ) -> list[VectorSearchHit]:
        import asyncio

        pinecone_filter: dict = {
            _TENANT_ID_KEY: {"$eq": tenant_id.value},
            _AGENT_ID_KEY: {"$eq": agent_id.value},
        }
        if metadata_filter:
            for key, value in metadata_filter.items():
                pinecone_filter[key] = {"$eq": value}

        response = await asyncio.to_thread(
            self._index.query,
            vector=query_embedding,
            top_k=top_k,
            filter=pinecone_filter,
            include_metadata=True,
        )

        hits: list[VectorSearchHit] = []
        for match in response.get("matches", []):
            score = match.get("score", 0.0)
            if score < score_threshold:
                continue
            metadata = dict(match.get("metadata", {}))
            text = metadata.pop("text", "")
            # Strip the isolation keys back out of metadata before
            # returning to the caller - they're an internal enforcement
            # detail, not part of the logical chunk metadata a use case
            # should see or accidentally rely on.
            metadata.pop(_TENANT_ID_KEY, None)
            metadata.pop(_AGENT_ID_KEY, None)
            hits.append(VectorSearchHit(
                vector_id=match["id"], text=text, score=score, metadata=metadata,
            ))
        return hits

    async def delete_by_ids(self, tenant_id: TenantId, agent_id: AgentId, vector_ids: list[str]) -> None:
        if not vector_ids:
            return
        import asyncio

        # Pinecone's delete-by-id doesn't itself check tenant/agent
        # ownership - we rely on vector_ids always originating from a
        # tenant-scoped read (e.g. KnowledgeDocument.chunk_ids, which are
        # only ever set by code that already validated tenant ownership)
        # rather than re-validating per-id here, since Pinecone has no
        # "delete if metadata matches" primitive for ID-based deletes.
        await asyncio.to_thread(self._index.delete, ids=vector_ids)

    async def delete_all_for_agent(self, tenant_id: TenantId, agent_id: AgentId) -> None:
        import asyncio

        await asyncio.to_thread(
            self._index.delete,
            filter={
                _TENANT_ID_KEY: {"$eq": tenant_id.value},
                _AGENT_ID_KEY: {"$eq": agent_id.value},
            },
        )
