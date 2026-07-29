from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.entities import LongTermMemoryItem, MemoryType
from src.domain.repositories import MemoryRepository
from src.domain.value_objects import AgentId, TenantId
from src.infrastructure.persistence.postgres.models import LongTermMemoryItemModel


def _to_entity(row: LongTermMemoryItemModel) -> LongTermMemoryItem:
    return LongTermMemoryItem(
        id=row.id,
        tenant_id=TenantId(str(row.tenant_id)),
        agent_id=AgentId(str(row.agent_id)),
        external_user_identifier=row.external_user_identifier,
        memory_type=MemoryType(row.memory_type),
        key=row.key,
        value=row.value,
        confidence=row.confidence,
        created_at=row.created_at,
        updated_at=row.updated_at,
        source_conversation_id=row.source_conversation_id,
        embedding_id=row.embedding_id,
        expires_at=row.expires_at,
    )


def _apply_entity_to_row(item: LongTermMemoryItem, row: LongTermMemoryItemModel) -> None:
    row.id = item.id
    row.tenant_id = uuid.UUID(item.tenant_id.value)
    row.agent_id = uuid.UUID(item.agent_id.value)
    row.external_user_identifier = item.external_user_identifier
    row.memory_type = item.memory_type.value
    row.key = item.key
    row.value = item.value
    row.confidence = item.confidence
    row.created_at = item.created_at
    row.updated_at = item.updated_at
    row.source_conversation_id = item.source_conversation_id
    row.embedding_id = item.embedding_id
    row.expires_at = item.expires_at


class SqlAlchemyMemoryRepository(MemoryRepository):

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, item: LongTermMemoryItem) -> None:
        row = await self._session.get(LongTermMemoryItemModel, item.id)
        if row is None:
            row = LongTermMemoryItemModel()
            self._session.add(row)
        _apply_entity_to_row(item, row)
        await self._session.flush()

    async def get_by_key(
        self, tenant_id: TenantId, agent_id: AgentId, external_user_identifier: str, key: str
    ) -> LongTermMemoryItem | None:
        stmt = select(LongTermMemoryItemModel).where(
            LongTermMemoryItemModel.tenant_id == uuid.UUID(tenant_id.value),
            LongTermMemoryItemModel.agent_id == uuid.UUID(agent_id.value),
            LongTermMemoryItemModel.external_user_identifier == external_user_identifier,
            LongTermMemoryItemModel.key == key,
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        return _to_entity(row) if row is not None else None

    async def list_for_user(
        self,
        tenant_id: TenantId,
        agent_id: AgentId,
        external_user_identifier: str,
        memory_type: MemoryType | None = None,
    ) -> list[LongTermMemoryItem]:
        from datetime import datetime, timezone

        stmt = select(LongTermMemoryItemModel).where(
            LongTermMemoryItemModel.tenant_id == uuid.UUID(tenant_id.value),
            LongTermMemoryItemModel.agent_id == uuid.UUID(agent_id.value),
            LongTermMemoryItemModel.external_user_identifier == external_user_identifier,
        )
        if memory_type is not None:
            stmt = stmt.where(LongTermMemoryItemModel.memory_type == memory_type.value)
        stmt = stmt.order_by(LongTermMemoryItemModel.updated_at.desc())

        result = await self._session.execute(stmt)
        rows = result.scalars().all()
        now = datetime.now(timezone.utc)
        # Expiry filtering done in Python (not SQL) deliberately - mirrors
        # LongTermMemoryItem.is_expired exactly so there is exactly one
        # definition of "expired" in the whole codebase, not a SQL
        # predicate that could silently drift from the entity's own logic.
        return [_to_entity(row) for row in rows if row.expires_at is None or row.expires_at > now]

    async def delete(self, tenant_id: TenantId, memory_id: str) -> None:
        row = await self._session.get(LongTermMemoryItemModel, memory_id)
        if row is not None and row.tenant_id == uuid.UUID(tenant_id.value):
            await self._session.delete(row)
            await self._session.flush()
