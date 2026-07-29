from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.entities import BillingPlan, Tenant, TenantStatus
from src.domain.repositories import TenantRepository
from src.domain.value_objects import BrandingConfig, TenantId
from src.infrastructure.persistence.postgres.models import TenantModel


def _to_entity(row: TenantModel) -> Tenant:
    return Tenant(
        id=TenantId(str(row.id)),
        name=row.name,
        slug=row.slug,
        branding=BrandingConfig(
            display_name=row.branding_display_name,
            primary_color=row.branding_primary_color,
            secondary_color=row.branding_secondary_color,
            logo_url=row.branding_logo_url,
            favicon_url=row.branding_favicon_url,
            widget_greeting=row.branding_widget_greeting,
            font_family=row.branding_font_family,
        ),
        status=TenantStatus(row.status),
        billing_plan=BillingPlan(row.billing_plan),
        created_at=row.created_at,
        updated_at=row.updated_at,
        trial_ends_at=row.trial_ends_at,
        metadata=dict(row.metadata_json or {}),
    )


def _apply_entity_to_row(tenant: Tenant, row: TenantModel) -> None:
    row.id = uuid.UUID(tenant.id.value)
    row.name = tenant.name
    row.slug = tenant.slug
    row.status = tenant.status.value
    row.billing_plan = tenant.billing_plan.value
    row.trial_ends_at = tenant.trial_ends_at
    row.branding_display_name = tenant.branding.display_name
    row.branding_primary_color = tenant.branding.primary_color
    row.branding_secondary_color = tenant.branding.secondary_color
    row.branding_logo_url = tenant.branding.logo_url
    row.branding_favicon_url = tenant.branding.favicon_url
    row.branding_widget_greeting = tenant.branding.widget_greeting
    row.branding_font_family = tenant.branding.font_family
    row.metadata_json = dict(tenant.metadata)


class SqlAlchemyTenantRepository(TenantRepository):
    """
    Real Postgres-backed implementation of TenantRepository. Takes an
    AsyncSession directly (not a session factory) so it composes with
    SqlAlchemyUnitOfWork - the use case/composition-root layer is
    responsible for opening one session/transaction per request and
    constructing one of these per repository interface needed, all
    sharing that session.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, tenant: Tenant) -> None:
        row = await self._session.get(TenantModel, uuid.UUID(tenant.id.value))
        if row is None:
            row = TenantModel()
            self._session.add(row)
        _apply_entity_to_row(tenant, row)
        await self._session.flush()

    async def get_by_id(self, tenant_id: TenantId) -> Tenant | None:
        row = await self._session.get(TenantModel, uuid.UUID(tenant_id.value))
        return _to_entity(row) if row is not None else None

    async def get_by_slug(self, slug: str) -> Tenant | None:
        result = await self._session.execute(select(TenantModel).where(TenantModel.slug == slug))
        row = result.scalar_one_or_none()
        return _to_entity(row) if row is not None else None

    async def list_all(self, limit: int = 100, offset: int = 0) -> list[Tenant]:
        result = await self._session.execute(
            select(TenantModel).order_by(TenantModel.created_at).limit(limit).offset(offset)
        )
        return [_to_entity(row) for row in result.scalars().all()]

    async def slug_exists(self, slug: str) -> bool:
        result = await self._session.execute(select(TenantModel.id).where(TenantModel.slug == slug))
        return result.scalar_one_or_none() is not None
