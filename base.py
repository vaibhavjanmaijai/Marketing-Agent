from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from src.domain.entities import Conversation, Message
from src.domain.value_objects import AgentId, ConversationId, TenantId


class ConversationRepository(ABC):

    @abstractmethod
    async def save(self, conversation: Conversation) -> None: ...

    @abstractmethod
    async def append_message(self, tenant_id: TenantId, message: Message) -> None:
        """
        Optimized path for the hot loop (every chat turn): append a single
        message without re-serializing/re-saving the whole conversation
        aggregate. `save()` remains available for full-aggregate updates
        (e.g. status transitions).
        """
        ...

    @abstractmethod
    async def get_by_id(
        self, conversation_id: ConversationId, tenant_id: TenantId
    ) -> Conversation | None: ...

    @abstractmethod
    async def get_active_for_external_user(
        self, tenant_id: TenantId, agent_id: AgentId, external_user_identifier: str
    ) -> Conversation | None:
        """Find an existing OPEN conversation to continue, rather than
        always starting a new one for the same end-user+agent."""
        ...

    @abstractmethod
    async def list_by_tenant(
        self,
        tenant_id: TenantId,
        agent_id: AgentId | None = None,
        since: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Conversation]: ...

    @abstractmethod
    async def count_since(self, tenant_id: TenantId, since: datetime) -> int:
        """Used for monthly-conversation quota enforcement."""
        ...
