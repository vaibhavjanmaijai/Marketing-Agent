from __future__ import annotations

from abc import ABC, abstractmethod

from src.domain.entities import Agent
from src.domain.value_objects import AgentId, TenantId


class AgentRepository(ABC):

    @abstractmethod
    async def save(self, agent: Agent) -> None: ...

    @abstractmethod
    async def get_by_id(self, agent_id: AgentId, tenant_id: TenantId) -> Agent | None: ...

    @abstractmethod
    async def get_by_slug(self, slug: str, tenant_id: TenantId) -> Agent | None: ...

    @abstractmethod
    async def list_by_tenant(self, tenant_id: TenantId) -> list[Agent]: ...

    @abstractmethod
    async def count_active_by_tenant(self, tenant_id: TenantId) -> int: ...
