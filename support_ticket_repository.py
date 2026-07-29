from __future__ import annotations

import asyncio
import copy
from datetime import datetime

from src.domain.entities import Conversation, ConversationStatus, Message
from src.domain.repositories import ConversationRepository
from src.domain.value_objects import AgentId, ConversationId, TenantId


class InMemoryConversationRepository(ConversationRepository):

    def __init__(self) -> None:
        self._by_id: dict[str, Conversation] = {}
        self._lock = asyncio.Lock()

    async def save(self, conversation: Conversation) -> None:
        async with self._lock:
            # Deep copy on write so callers mutating their in-hand reference
            # after save() can't silently corrupt "persisted" state -
            # mirrors how a real ORM session boundary behaves.
            self._by_id[conversation.id.value] = copy.deepcopy(conversation)

    async def append_message(self, tenant_id: TenantId, message: Message) -> None:
        async with self._lock:
            convo = self._by_id.get(message.conversation_id.value)
            if convo is None or convo.tenant_id != tenant_id:
                raise ValueError(
                    f"Cannot append message: conversation {message.conversation_id} "
                    f"not found for tenant {tenant_id}."
                )
            convo.append_message(message)

    async def get_by_id(
        self, conversation_id: ConversationId, tenant_id: TenantId
    ) -> Conversation | None:
        convo = self._by_id.get(conversation_id.value)
        if convo is None or convo.tenant_id != tenant_id:
            return None
        return copy.deepcopy(convo)

    async def get_active_for_external_user(
        self, tenant_id: TenantId, agent_id: AgentId, external_user_identifier: str
    ) -> Conversation | None:
        candidates = [
            c
            for c in self._by_id.values()
            if c.tenant_id == tenant_id
            and c.agent_id == agent_id
            and c.external_user_identifier == external_user_identifier
            and c.status == ConversationStatus.OPEN
        ]
        if not candidates:
            return None
        latest = max(candidates, key=lambda c: c.updated_at)
        return copy.deepcopy(latest)

    async def list_by_tenant(
        self,
        tenant_id: TenantId,
        agent_id: AgentId | None = None,
        since: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Conversation]:
        items = [c for c in self._by_id.values() if c.tenant_id == tenant_id]
        if agent_id is not None:
            items = [c for c in items if c.agent_id == agent_id]
        if since is not None:
            items = [c for c in items if c.created_at >= since]
        items.sort(key=lambda c: c.created_at, reverse=True)
        return [copy.deepcopy(c) for c in items[offset : offset + limit]]

    async def count_since(self, tenant_id: TenantId, since: datetime) -> int:
        return sum(
            1
            for c in self._by_id.values()
            if c.tenant_id == tenant_id and c.created_at >= since
        )
