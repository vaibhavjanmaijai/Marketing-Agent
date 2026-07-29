from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.entities import User
from src.domain.repositories import UserRepository
from src.domain.value_objects import Email, TenantId, UserId, UserRole
from src.infrastructure.persistence.postgres.models import UserModel


def _to_entity(row: UserModel) -> User:
    return User(
        id=UserId(str(row.id)),
        email=Email(row.email),
        full_name=row.full_name,
        role=UserRole(row.role),
        password_hash=row.password_hash,
        tenant_id=TenantId(str(row.tenant_id)) if row.tenant_id else None,
        is_active=row.is_active,
        created_at=row.created_at,
        updated_at=row.updated_at,
        last_login_at=row.last_login_at,
        metadata=dict(row.metadata_json or {}),
    )


def _apply_entity_to_row(user: User, row: UserModel) -> None:
    row.id = uuid.UUID(user.id.value)
    row.email = str(user.email)
    row.full_name = user.full_name
    row.role = user.role.value
    row.password_hash = user.password_hash
    row.tenant_id = uuid.UUID(user.tenant_id.value) if user.tenant_id else None
    row.is_active = user.is_active
    row.last_login_at = user.last_login_at
    row.metadata_json = dict(user.metadata)


class SqlAlchemyUserRepository(UserRepository):

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, user: User) -> None:
        row = await self._session.get(UserModel, uuid.UUID(user.id.value))
        if row is None:
            row = UserModel()
            self._session.add(row)
        _apply_entity_to_row(user, row)
        await self._session.flush()

    async def get_by_id(self, user_id: UserId, tenant_id: TenantId | None) -> User | None:
        row = await self._session.get(UserModel, uuid.UUID(user_id.value))
        if row is None:
            return None
        if not self._tenant_matches(row, tenant_id):
            return None
        return _to_entity(row)

    async def get_by_email(self, email: Email, tenant_id: TenantId | None) -> User | None:
        stmt = select(UserModel).where(UserModel.email == str(email))
        stmt = stmt.where(UserModel.tenant_id == (uuid.UUID(tenant_id.value) if tenant_id else None))
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        return _to_entity(row) if row is not None else None

    async def get_super_admin_by_email(self, email: Email) -> User | None:
        stmt = select(UserModel).where(
            UserModel.email == str(email), UserModel.role == UserRole.SUPER_ADMIN.value
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        return _to_entity(row) if row is not None else None

    async def list_by_tenant(self, tenant_id: TenantId, limit: int = 100, offset: int = 0) -> list[User]:
        stmt = (
            select(UserModel)
            .where(UserModel.tenant_id == uuid.UUID(tenant_id.value))
            .order_by(UserModel.created_at)
            .limit(limit)
            .offset(offset)
        )
        result = await self._session.execute(stmt)
        return [_to_entity(row) for row in result.scalars().all()]

    async def email_exists(self, email: Email, tenant_id: TenantId | None) -> bool:
        stmt = select(UserModel.id).where(UserModel.email == str(email))
        stmt = stmt.where(UserModel.tenant_id == (uuid.UUID(tenant_id.value) if tenant_id else None))
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none() is not None

    @staticmethod
    def _tenant_matches(row: UserModel, tenant_id: TenantId | None) -> bool:
        if tenant_id is None:
            return row.role == UserRole.SUPER_ADMIN.value
        return row.tenant_id == uuid.UUID(tenant_id.value)
