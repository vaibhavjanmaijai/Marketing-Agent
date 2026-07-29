from __future__ import annotations

import asyncio

from src.domain.entities import LongTermMemoryItem, MemoryType
from src.domain.repositories import MemoryRepository
from src.domain.value_objects import AgentId, TenantId


class InMemoryMemoryRepository(MemoryRepository):

    def __init__(self) -> None:
        self._by_id: dict[str, LongTermMemoryItem] = {}
        self._lock = asyncio.Lock()

    async def save(self, item: LongTermMemoryItem) -> None:
        async with self._lock:
            self._by_id[item.id] = item

    async def get_by_key(
        self,
        tenant_id: TenantId,
        agent_id: AgentId,
        external_user_identifier: str,
        key: str,
    ) -> LongTermMemoryItem | None:
        for item in self._by_id.values():
            if (
                item.tenant_id == tenant_id
                and item.agent_id == agent_id
                and item.external_user_identifier == external_user_identifier
                and item.key == key
            ):
                return item
        return None

    async def list_for_user(
        self,
        tenant_id: TenantId,
        agent_id: AgentId,
        external_user_identifier: str,
        memory_type: MemoryType | None = None,
    ) -> list[LongTermMemoryItem]:
        items = [
            i
            for i in self._by_id.values()
            if i.tenant_id == tenant_id
            and i.agent_id == agent_id
            and i.external_user_identifier == external_user_identifier
            and not i.is_expired
        ]
        if memory_type is not None:
            items = [i for i in items if i.memory_type == memory_type]
        return sorted(items, key=lambda i: i.updated_at, reverse=True)

    async def delete(self, tenant_id: TenantId, memory_id: str) -> None:
        async with self._lock:
            item = self._by_id.get(memory_id)
            if item is not None and item.tenant_id == tenant_id:
                del self._by_id[memory_id]
