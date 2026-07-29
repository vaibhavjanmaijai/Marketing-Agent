from __future__ import annotations

import asyncio
from datetime import datetime

from src.domain.entities import (
    AnalyticsEvent,
    AnalyticsEventType,
    ApiKey,
    AuditLogEntry,
    KnowledgeDocument,
    Lead,
    LeadStatus,
)
from src.domain.repositories import (
    AnalyticsRepository,
    ApiKeyRepository,
    AuditLogRepository,
    KnowledgeDocumentRepository,
    LeadRepository,
)
from src.domain.value_objects import AgentId, ApiKeyHash, DocumentId, LeadId, TenantId


class InMemoryLeadRepository(LeadRepository):

    def __init__(self) -> None:
        self._by_id: dict[str, Lead] = {}
        self._lock = asyncio.Lock()

    async def save(self, lead: Lead) -> None:
        async with self._lock:
            self._by_id[lead.id.value] = lead

    async def get_by_id(self, lead_id: LeadId, tenant_id: TenantId) -> Lead | None:
        lead = self._by_id.get(lead_id.value)
        if lead is None or lead.tenant_id != tenant_id:
            return None
        return lead

    async def list_by_tenant(
        self,
        tenant_id: TenantId,
        agent_id: AgentId | None = None,
        status: LeadStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Lead]:
        items = [l for l in self._by_id.values() if l.tenant_id == tenant_id]
        if agent_id is not None:
            items = [l for l in items if l.agent_id == agent_id]
        if status is not None:
            items = [l for l in items if l.status == status]
        items.sort(key=lambda l: l.created_at, reverse=True)
        return items[offset : offset + limit]

    async def find_duplicate(
        self, tenant_id: TenantId, agent_id: AgentId, email: str | None, phone: str | None
    ) -> Lead | None:
        for lead in self._by_id.values():
            if lead.tenant_id != tenant_id or lead.agent_id != agent_id:
                continue
            if email and lead.contact_email == email:
                return lead
            if phone and lead.contact_phone == phone:
                return lead
        return None


class InMemoryKnowledgeDocumentRepository(KnowledgeDocumentRepository):

    def __init__(self) -> None:
        self._by_id: dict[str, KnowledgeDocument] = {}
        self._lock = asyncio.Lock()

    async def save(self, document: KnowledgeDocument) -> None:
        async with self._lock:
            self._by_id[document.id.value] = document

    async def get_by_id(
        self, document_id: DocumentId, tenant_id: TenantId
    ) -> KnowledgeDocument | None:
        doc = self._by_id.get(document_id.value)
        if doc is None or doc.tenant_id != tenant_id:
            return None
        return doc

    async def list_by_agent(self, tenant_id: TenantId, agent_id: AgentId) -> list[KnowledgeDocument]:
        return sorted(
            (
                d
                for d in self._by_id.values()
                if d.tenant_id == tenant_id and d.agent_id == agent_id
            ),
            key=lambda d: d.created_at,
            reverse=True,
        )

    async def delete(self, document_id: DocumentId, tenant_id: TenantId) -> None:
        async with self._lock:
            doc = self._by_id.get(document_id.value)
            if doc is not None and doc.tenant_id == tenant_id:
                del self._by_id[document_id.value]

    async def count_by_agent(self, tenant_id: TenantId, agent_id: AgentId) -> int:
        return sum(
            1
            for d in self._by_id.values()
            if d.tenant_id == tenant_id and d.agent_id == agent_id
        )


class InMemoryApiKeyRepository(ApiKeyRepository):

    def __init__(self) -> None:
        self._by_id: dict[str, ApiKey] = {}
        self._lock = asyncio.Lock()

    async def save(self, api_key: ApiKey) -> None:
        async with self._lock:
            self._by_id[api_key.id] = api_key

    async def get_by_hash(self, key_hash: ApiKeyHash) -> ApiKey | None:
        for key in self._by_id.values():
            if key.key_hash == key_hash:
                return key
        return None

    async def list_by_tenant(self, tenant_id: TenantId) -> list[ApiKey]:
        return [k for k in self._by_id.values() if k.tenant_id == tenant_id]

    async def count_active_by_tenant(self, tenant_id: TenantId) -> int:
        return sum(1 for k in self._by_id.values() if k.tenant_id == tenant_id and k.is_valid)


class InMemoryAnalyticsRepository(AnalyticsRepository):

    def __init__(self) -> None:
        self._events: list[AnalyticsEvent] = []
        self._lock = asyncio.Lock()

    async def record(self, event: AnalyticsEvent) -> None:
        async with self._lock:
            self._events.append(event)

    async def count_by_type(
        self,
        tenant_id: TenantId,
        event_type: AnalyticsEventType,
        since: datetime,
        agent_id: AgentId | None = None,
    ) -> int:
        return sum(
            1
            for e in self._events
            if e.tenant_id == tenant_id
            and e.event_type == event_type
            and e.occurred_at >= since
            and (agent_id is None or e.agent_id == agent_id)
        )

    async def aggregate_daily_counts(
        self,
        tenant_id: TenantId,
        event_type: AnalyticsEventType,
        since: datetime,
        until: datetime,
        agent_id: AgentId | None = None,
    ) -> list[tuple[datetime, int]]:
        buckets: dict[str, int] = {}
        for e in self._events:
            if e.tenant_id != tenant_id or e.event_type != event_type:
                continue
            if not (since <= e.occurred_at <= until):
                continue
            if agent_id is not None and e.agent_id != agent_id:
                continue
            day_key = e.occurred_at.date().isoformat()
            buckets[day_key] = buckets.get(day_key, 0) + 1
        return sorted(
            ((datetime.fromisoformat(k), v) for k, v in buckets.items()), key=lambda x: x[0]
        )


class InMemoryAuditLogRepository(AuditLogRepository):

    def __init__(self) -> None:
        self._entries: list[AuditLogEntry] = []
        self._lock = asyncio.Lock()

    async def add(self, entry: AuditLogEntry) -> None:
        async with self._lock:
            self._entries.append(entry)

    async def list_by_tenant(
        self, tenant_id: TenantId, limit: int = 100, offset: int = 0
    ) -> list[AuditLogEntry]:
        items = [e for e in self._entries if e.tenant_id == tenant_id]
        items.sort(key=lambda e: e.occurred_at, reverse=True)
        return items[offset : offset + limit]

    async def list_platform_wide(self, limit: int = 100, offset: int = 0) -> list[AuditLogEntry]:
        items = sorted(self._entries, key=lambda e: e.occurred_at, reverse=True)
        return items[offset : offset + limit]
