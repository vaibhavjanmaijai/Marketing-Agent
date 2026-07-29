from __future__ import annotations

import asyncio

from src.domain.entities import User
from src.domain.repositories import UserRepository
from src.domain.value_objects import Email, TenantId, UserId, UserRole


class InMemoryUserRepository(UserRepository):

    def __init__(self) -> None:
        self._by_id: dict[str, User] = {}
        self._lock = asyncio.Lock()

    async def save(self, user: User) -> None:
        async with self._lock:
            self._by_id[user.id.value] = user

    async def get_by_id(self, user_id: UserId, tenant_id: TenantId | None) -> User | None:
        user = self._by_id.get(user_id.value)
        if user is None:
            return None
        if not self._tenant_matches(user, tenant_id):
            return None
        return user

    async def get_by_email(self, email: Email, tenant_id: TenantId | None) -> User | None:
        for user in self._by_id.values():
            if user.email == email and self._tenant_matches(user, tenant_id):
                return user
        return None

    async def get_super_admin_by_email(self, email: Email) -> User | None:
        for user in self._by_id.values():
            if user.email == email and user.role == UserRole.SUPER_ADMIN:
                return user
        return None

    async def list_by_tenant(
        self, tenant_id: TenantId, limit: int = 100, offset: int = 0
    ) -> list[User]:
        items = sorted(
            (u for u in self._by_id.values() if u.tenant_id == tenant_id),
            key=lambda u: u.created_at,
        )
        return items[offset : offset + limit]

    async def email_exists(self, email: Email, tenant_id: TenantId | None) -> bool:
        return any(
            u.email == email and self._tenant_matches(u, tenant_id) for u in self._by_id.values()
        )

    @staticmethod
    def _tenant_matches(user: User, tenant_id: TenantId | None) -> bool:
        if tenant_id is None:
            # Looking up without a tenant scope is only meaningful for
            # super admins; non-scoped lookups never match tenant-scoped users.
            return user.role == UserRole.SUPER_ADMIN
        return user.tenant_id == tenant_id
