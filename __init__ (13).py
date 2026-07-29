from __future__ import annotations

import uuid

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.persistence.postgres.models.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class TenantModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    The one table NOT scoped by tenant_id (it defines tenants). No RLS
    policy is needed here in the sense of filtering by tenant - but it
    still has RLS enabled with a super-admin-only policy in the migration,
    so a misconfigured connection role can't read across all tenants by
    accident.
    """

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="trial")
    billing_plan: Mapped[str] = mapped_column(String(20), nullable=False, default="trial")
    trial_ends_at: Mapped[uuid.UUID | None] = mapped_column(nullable=True)

    # Branding fields flattened rather than a JSON blob for the parts an
    # admin dashboard might want to query/filter on; free-form extras go
    # in branding_extra.
    branding_display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    branding_primary_color: Mapped[str] = mapped_column(String(7), nullable=False)
    branding_secondary_color: Mapped[str] = mapped_column(String(7), nullable=False)
    branding_logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    branding_favicon_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    branding_widget_greeting: Mapped[str] = mapped_column(String(500), nullable=False)
    branding_font_family: Mapped[str] = mapped_column(String(200), nullable=False)

    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
