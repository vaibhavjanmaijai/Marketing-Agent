from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.entities import (
    AnalyticsEvent,
    AnalyticsEventType,
    ApiKey,
    ApiKeyScope,
    AuditAction,
    AuditLogEntry,
    DocumentIndexStatus,
    DocumentSourceType,
    KnowledgeDocument,
    Lead,
    LeadSource,
    LeadStatus,
)
from src.domain.repositories import (
    AnalyticsRepository,
    ApiKeyRepository,
    AuditLogRepository,
    KnowledgeDocumentRepository,
    LeadRepository,
)
from src.domain.value_objects import (
    AgentId,
    ApiKeyHash,
    ConversationId,
    DocumentId,
    KnowledgeDomain,
    LeadId,
    TenantId,
)
from src.infrastructure.persistence.postgres.models import (
    AnalyticsEventModel,
    ApiKeyModel,
    AuditLogEntryModel,
    KnowledgeDocumentModel,
    LeadModel,
)

# --------------------------------------------------------------------------
# Lead
# --------------------------------------------------------------------------


def _lead_to_entity(row: LeadModel) -> Lead:
    return Lead(
        id=LeadId(str(row.id)),
        tenant_id=TenantId(str(row.tenant_id)),
        agent_id=AgentId(str(row.agent_id)),
        status=LeadStatus(row.status),
        source=LeadSource(row.source),
        contact_name=row.contact_name,
        contact_email=row.contact_email,
        contact_phone=row.contact_phone,
        notes=row.notes,
        qualification_data=dict(row.qualification_data or {}),
        created_at=row.created_at,
        updated_at=row.updated_at,
        source_conversation_id=ConversationId(str(row.source_conversation_id)) if row.source_conversation_id else None,
        assigned_to_user_id=str(row.assigned_to_user_id) if row.assigned_to_user_id else None,
        tags=list(row.tags or []),
        metadata=dict(row.metadata_json or {}),
    )


def _lead_apply_to_row(lead: Lead, row: LeadModel) -> None:
    row.id = uuid.UUID(lead.id.value)
    row.tenant_id = uuid.UUID(lead.tenant_id.value)
    row.agent_id = uuid.UUID(lead.agent_id.value)
    row.status = lead.status.value
    row.source = lead.source.value
    row.contact_name = lead.contact_name
    row.contact_email = lead.contact_email
    row.contact_phone = lead.contact_phone
    row.notes = lead.notes
    row.qualification_data = dict(lead.qualification_data)
    row.source_conversation_id = uuid.UUID(lead.source_conversation_id.value) if lead.source_conversation_id else None
    row.assigned_to_user_id = uuid.UUID(lead.assigned_to_user_id) if lead.assigned_to_user_id else None
    row.tags = list(lead.tags)
    row.metadata_json = dict(lead.metadata)


class SqlAlchemyLeadRepository(LeadRepository):

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, lead: Lead) -> None:
        row = await self._session.get(LeadModel, uuid.UUID(lead.id.value))
        if row is None:
            row = LeadModel()
            self._session.add(row)
        _lead_apply_to_row(lead, row)
        await self._session.flush()

    async def get_by_id(self, lead_id: LeadId, tenant_id: TenantId) -> Lead | None:
        row = await self._session.get(LeadModel, uuid.UUID(lead_id.value))
        if row is None or row.tenant_id != uuid.UUID(tenant_id.value):
            return None
        return _lead_to_entity(row)

    async def list_by_tenant(
        self,
        tenant_id: TenantId,
        agent_id: AgentId | None = None,
        status: LeadStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Lead]:
        stmt = select(LeadModel).where(LeadModel.tenant_id == uuid.UUID(tenant_id.value))
        if agent_id is not None:
            stmt = stmt.where(LeadModel.agent_id == uuid.UUID(agent_id.value))
        if status is not None:
            stmt = stmt.where(LeadModel.status == status.value)
        stmt = stmt.order_by(LeadModel.created_at.desc()).limit(limit).offset(offset)
        result = await self._session.execute(stmt)
        return [_lead_to_entity(row) for row in result.scalars().all()]

    async def find_duplicate(
        self, tenant_id: TenantId, agent_id: AgentId, email: str | None, phone: str | None
    ) -> Lead | None:
        if not email and not phone:
            return None
        stmt = select(LeadModel).where(
            LeadModel.tenant_id == uuid.UUID(tenant_id.value),
            LeadModel.agent_id == uuid.UUID(agent_id.value),
        )
        conditions = []
        if email:
            conditions.append(LeadModel.contact_email == email)
        if phone:
            conditions.append(LeadModel.contact_phone == phone)

        stmt = stmt.where(or_(*conditions)).order_by(LeadModel.created_at.desc()).limit(1)
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        return _lead_to_entity(row) if row is not None else None


# --------------------------------------------------------------------------
# KnowledgeDocument
# --------------------------------------------------------------------------


def _doc_to_entity(row: KnowledgeDocumentModel) -> KnowledgeDocument:
    return KnowledgeDocument(
        id=DocumentId(str(row.id)),
        tenant_id=TenantId(str(row.tenant_id)),
        agent_id=AgentId(str(row.agent_id)),
        title=row.title,
        source_type=DocumentSourceType(row.source_type),
        domain=KnowledgeDomain(row.domain),
        raw_content=row.raw_content,
        index_status=DocumentIndexStatus(row.index_status),
        created_at=row.created_at,
        updated_at=row.updated_at,
        chunk_ids=list(row.chunk_ids or []),
        source_url=row.source_url,
        file_storage_key=row.file_storage_key,
        indexing_error=row.indexing_error,
        metadata=dict(row.metadata_json or {}),
    )


def _doc_apply_to_row(doc: KnowledgeDocument, row: KnowledgeDocumentModel) -> None:
    row.id = uuid.UUID(doc.id.value)
    row.tenant_id = uuid.UUID(doc.tenant_id.value)
    row.agent_id = uuid.UUID(doc.agent_id.value)
    row.title = doc.title
    row.source_type = doc.source_type.value
    row.domain = doc.domain.value
    row.raw_content = doc.raw_content
    row.index_status = doc.index_status.value
    row.chunk_ids = list(doc.chunk_ids)
    row.source_url = doc.source_url
    row.file_storage_key = doc.file_storage_key
    row.indexing_error = doc.indexing_error
    row.metadata_json = dict(doc.metadata)


class SqlAlchemyKnowledgeDocumentRepository(KnowledgeDocumentRepository):

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, document: KnowledgeDocument) -> None:
        row = await self._session.get(KnowledgeDocumentModel, uuid.UUID(document.id.value))
        if row is None:
            row = KnowledgeDocumentModel()
            self._session.add(row)
        _doc_apply_to_row(document, row)
        await self._session.flush()

    async def get_by_id(self, document_id: DocumentId, tenant_id: TenantId) -> KnowledgeDocument | None:
        row = await self._session.get(KnowledgeDocumentModel, uuid.UUID(document_id.value))
        if row is None or row.tenant_id != uuid.UUID(tenant_id.value):
            return None
        return _doc_to_entity(row)

    async def list_by_agent(self, tenant_id: TenantId, agent_id: AgentId) -> list[KnowledgeDocument]:
        stmt = (
            select(KnowledgeDocumentModel)
            .where(
                KnowledgeDocumentModel.tenant_id == uuid.UUID(tenant_id.value),
                KnowledgeDocumentModel.agent_id == uuid.UUID(agent_id.value),
            )
            .order_by(KnowledgeDocumentModel.created_at.desc())
        )
        result = await self._session.execute(stmt)
        return [_doc_to_entity(row) for row in result.scalars().all()]

    async def delete(self, document_id: DocumentId, tenant_id: TenantId) -> None:
        row = await self._session.get(KnowledgeDocumentModel, uuid.UUID(document_id.value))
        if row is not None and row.tenant_id == uuid.UUID(tenant_id.value):
            await self._session.delete(row)
            await self._session.flush()

    async def count_by_agent(self, tenant_id: TenantId, agent_id: AgentId) -> int:
        stmt = select(func.count(KnowledgeDocumentModel.id)).where(
            KnowledgeDocumentModel.tenant_id == uuid.UUID(tenant_id.value),
            KnowledgeDocumentModel.agent_id == uuid.UUID(agent_id.value),
        )
        result = await self._session.execute(stmt)
        return result.scalar_one()


# --------------------------------------------------------------------------
# ApiKey
# --------------------------------------------------------------------------


def _apikey_to_entity(row: ApiKeyModel) -> ApiKey:
    return ApiKey(
        id=row.id,
        tenant_id=TenantId(str(row.tenant_id)),
        key_hash=ApiKeyHash(row.key_hash),
        key_prefix=row.key_prefix,
        label=row.label,
        scopes=tuple(ApiKeyScope(s) for s in row.scopes),
        is_active=row.is_active,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
    )


def _apikey_apply_to_row(api_key: ApiKey, row: ApiKeyModel) -> None:
    row.id = api_key.id
    row.tenant_id = uuid.UUID(api_key.tenant_id.value)
    row.key_hash = str(api_key.key_hash)
    row.key_prefix = api_key.key_prefix
    row.label = api_key.label
    row.scopes = [s.value for s in api_key.scopes]
    row.is_active = api_key.is_active
    row.created_at = api_key.created_at
    row.last_used_at = api_key.last_used_at
    row.expires_at = api_key.expires_at
    row.revoked_at = api_key.revoked_at


class SqlAlchemyApiKeyRepository(ApiKeyRepository):

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, api_key: ApiKey) -> None:
        row = await self._session.get(ApiKeyModel, api_key.id)
        if row is None:
            row = ApiKeyModel()
            self._session.add(row)
        _apikey_apply_to_row(api_key, row)
        await self._session.flush()

    async def get_by_hash(self, key_hash: ApiKeyHash) -> ApiKey | None:
        stmt = select(ApiKeyModel).where(ApiKeyModel.key_hash == str(key_hash))
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        return _apikey_to_entity(row) if row is not None else None

    async def list_by_tenant(self, tenant_id: TenantId) -> list[ApiKey]:
        stmt = select(ApiKeyModel).where(ApiKeyModel.tenant_id == uuid.UUID(tenant_id.value))
        result = await self._session.execute(stmt)
        return [_apikey_to_entity(row) for row in result.scalars().all()]

    async def count_active_by_tenant(self, tenant_id: TenantId) -> int:
        stmt = select(func.count(ApiKeyModel.id)).where(
            ApiKeyModel.tenant_id == uuid.UUID(tenant_id.value),
            ApiKeyModel.is_active.is_(True),
            ApiKeyModel.revoked_at.is_(None),
        )
        result = await self._session.execute(stmt)
        return result.scalar_one()


# --------------------------------------------------------------------------
# Analytics
# --------------------------------------------------------------------------


class SqlAlchemyAnalyticsRepository(AnalyticsRepository):

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(self, event: AnalyticsEvent) -> None:
        row = AnalyticsEventModel(
            id=event.id,
            tenant_id=uuid.UUID(event.tenant_id.value),
            agent_id=uuid.UUID(event.agent_id.value) if event.agent_id else None,
            event_type=event.event_type.value,
            occurred_at=event.occurred_at,
            conversation_id=event.conversation_id,
            properties=dict(event.properties),
        )
        self._session.add(row)
        await self._session.flush()

    async def count_by_type(
        self,
        tenant_id: TenantId,
        event_type: AnalyticsEventType,
        since: datetime,
        agent_id: AgentId | None = None,
    ) -> int:
        stmt = select(func.count(AnalyticsEventModel.id)).where(
            AnalyticsEventModel.tenant_id == uuid.UUID(tenant_id.value),
            AnalyticsEventModel.event_type == event_type.value,
            AnalyticsEventModel.occurred_at >= since,
        )
        if agent_id is not None:
            stmt = stmt.where(AnalyticsEventModel.agent_id == uuid.UUID(agent_id.value))
        result = await self._session.execute(stmt)
        return result.scalar_one()

    async def aggregate_daily_counts(
        self,
        tenant_id: TenantId,
        event_type: AnalyticsEventType,
        since: datetime,
        until: datetime,
        agent_id: AgentId | None = None,
    ) -> list[tuple[datetime, int]]:
        day_bucket = func.date_trunc("day", AnalyticsEventModel.occurred_at)
        stmt = (
            select(day_bucket.label("day"), func.count(AnalyticsEventModel.id))
            .where(
                AnalyticsEventModel.tenant_id == uuid.UUID(tenant_id.value),
                AnalyticsEventModel.event_type == event_type.value,
                AnalyticsEventModel.occurred_at >= since,
                AnalyticsEventModel.occurred_at <= until,
            )
            .group_by(day_bucket)
            .order_by(day_bucket)
        )
        if agent_id is not None:
            stmt = stmt.where(AnalyticsEventModel.agent_id == uuid.UUID(agent_id.value))
        result = await self._session.execute(stmt)
        return [(row[0], row[1]) for row in result.all()]


# --------------------------------------------------------------------------
# AuditLog
# --------------------------------------------------------------------------


def _audit_to_entity(row: AuditLogEntryModel) -> AuditLogEntry:
    return AuditLogEntry(
        id=row.id,
        tenant_id=TenantId(str(row.tenant_id)) if row.tenant_id else None,
        actor_user_id=row.actor_user_id,
        actor_api_key_id=row.actor_api_key_id,
        action=AuditAction(row.action),
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        occurred_at=row.occurred_at,
        ip_address=row.ip_address,
        user_agent=row.user_agent,
        details=dict(row.details or {}),
    )


class SqlAlchemyAuditLogRepository(AuditLogRepository):
    """No update/delete methods exposed - matches the abstract interface,
    which intentionally has no mutation path for audit entries."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, entry: AuditLogEntry) -> None:
        row = AuditLogEntryModel(
            id=entry.id,
            tenant_id=uuid.UUID(entry.tenant_id.value) if entry.tenant_id else None,
            actor_user_id=entry.actor_user_id,
            actor_api_key_id=entry.actor_api_key_id,
            action=entry.action.value,
            resource_type=entry.resource_type,
            resource_id=entry.resource_id,
            occurred_at=entry.occurred_at,
            ip_address=entry.ip_address,
            user_agent=entry.user_agent,
            details=dict(entry.details),
        )
        self._session.add(row)
        await self._session.flush()

    async def list_by_tenant(self, tenant_id: TenantId, limit: int = 100, offset: int = 0) -> list[AuditLogEntry]:
        stmt = (
            select(AuditLogEntryModel)
            .where(AuditLogEntryModel.tenant_id == uuid.UUID(tenant_id.value))
            .order_by(AuditLogEntryModel.occurred_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return [_audit_to_entity(row) for row in result.scalars().all()]

    async def list_platform_wide(self, limit: int = 100, offset: int = 0) -> list[AuditLogEntry]:
        stmt = (
            select(AuditLogEntryModel)
            .order_by(AuditLogEntryModel.occurred_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return [_audit_to_entity(row) for row in result.scalars().all()]
