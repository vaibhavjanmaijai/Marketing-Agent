from __future__ import annotations

from abc import ABC, abstractmethod

from src.domain.entities import User
from src.domain.value_objects import Email, TenantId, UserId


class UserRepository(ABC):
    """
    Every read/write below that isn't explicitly platform-level (super
    admin lookup) takes tenant_id and the implementation MUST include it
    in the WHERE clause - this is the repository-level half of tenant
    isolation; RLS at the Postgres layer is the backstop, this is the
    primary guard.
    """

    @abstractmethod
    async def save(self, user: User) -> None: ...

    @abstractmethod
    async def get_by_id(self, user_id: UserId, tenant_id: TenantId | None) -> User | None: ...

    @abstractmethod
    async def get_by_email(self, email: Email, tenant_id: TenantId | None) -> User | None: ...

    @abstractmethod
    async def get_super_admin_by_email(self, email: Email) -> User | None: ...

    @abstractmethod
    async def list_by_tenant(
        self, tenant_id: TenantId, limit: int = 100, offset: int = 0
    ) -> list[User]: ...

    @abstractmethod
    async def email_exists(self, email: Email, tenant_id: TenantId | None) -> bool: ...
