from __future__ import annotations

import asyncio

from src.domain.entities import Agent, AgentStatus
from src.domain.repositories import AgentRepository
from src.domain.value_objects import AgentId, TenantId


class InMemoryAgentRepository(AgentRepository):

    def __init__(self) -> None:
        self._by_id: dict[str, Agent] = {}
        self._lock = asyncio.Lock()

    async def save(self, agent: Agent) -> None:
        async with self._lock:
            self._by_id[agent.id.value] = agent

    async def get_by_id(self, agent_id: AgentId, tenant_id: TenantId) -> Agent | None:
        agent = self._by_id.get(agent_id.value)
        if agent is None or agent.tenant_id != tenant_id:
            return None
        return agent

    async def get_by_slug(self, slug: str, tenant_id: TenantId) -> Agent | None:
        for agent in self._by_id.values():
            if agent.slug == slug and agent.tenant_id == tenant_id:
                return agent
        return None

    async def list_by_tenant(self, tenant_id: TenantId) -> list[Agent]:
        return sorted(
            (a for a in self._by_id.values() if a.tenant_id == tenant_id),
            key=lambda a: a.created_at,
        )

    async def count_active_by_tenant(self, tenant_id: TenantId) -> int:
        return sum(
            1
            for a in self._by_id.values()
            if a.tenant_id == tenant_id and a.status == AgentStatus.ACTIVE
        )
