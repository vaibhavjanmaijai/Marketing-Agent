from __future__ import annotations

import asyncio

from src.domain.entities import Tenant
from src.domain.repositories import TenantRepository
from src.domain.value_objects import TenantId


class InMemoryTenantRepository(TenantRepository):
    """
    Real, fully-functional implementation backed by a dict - not a mock.
    Used for local development without Docker/Postgres and as the backing
    store for the application-layer test suite. A lock guards mutation
    since this may be exercised by concurrent async use cases under
    pytest-asyncio's event loop.
    """

    def __init__(self) -> None:
        self._by_id: dict[str, Tenant] = {}
        self._lock = asyncio.Lock()

    async def save(self, tenant: Tenant) -> None:
        async with self._lock:
            self._by_id[tenant.id.value] = tenant

    async def get_by_id(self, tenant_id: TenantId) -> Tenant | None:
        return self._by_id.get(tenant_id.value)

    async def get_by_slug(self, slug: str) -> Tenant | None:
        for tenant in self._by_id.values():
            if tenant.slug == slug:
                return tenant
        return None

    async def list_all(self, limit: int = 100, offset: int = 0) -> list[Tenant]:
        items = sorted(self._by_id.values(), key=lambda t: t.created_at)
        return items[offset : offset + limit]

    async def slug_exists(self, slug: str) -> bool:
        return any(t.slug == slug for t in self._by_id.values())
