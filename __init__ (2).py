from __future__ import annotations

from abc import ABC, abstractmethod

from src.domain.entities import Tenant
from src.domain.value_objects import TenantId


class TenantRepository(ABC):
    """
    Port for Tenant persistence. Note there is deliberately no tenant_id
    filter parameter on these methods other than the id/slug being looked
    up - Tenant is the one aggregate that sits *above* tenant scoping, not
    within it. Every other repository interface in this module takes a
    mandatory tenant_id and must enforce it at the query level (WHERE
    tenant_id = :tenant_id) in addition to whatever RLS does at the
    database level - defense in depth, not either/or.
    """

    @abstractmethod
    async def save(self, tenant: Tenant) -> None: ...

    @abstractmethod
    async def get_by_id(self, tenant_id: TenantId) -> Tenant | None: ...

    @abstractmethod
    async def get_by_slug(self, slug: str) -> Tenant | None: ...

    @abstractmethod
    async def list_all(self, limit: int = 100, offset: int = 0) -> list[Tenant]: ...

    @abstractmethod
    async def slug_exists(self, slug: str) -> bool: ...
