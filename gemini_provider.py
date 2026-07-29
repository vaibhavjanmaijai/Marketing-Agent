"""
SQLAlchemy 2.0-style declarative models for the platform's PostgreSQL
schema.

IMPORTANT - this module requires `sqlalchemy[asyncio]` and `asyncpg`,
neither of which are installed in the sandbox this was built in (no
network access for pip install). This code has been written carefully
against the documented SQLAlchemy 2.0 API and reviewed by hand, but it has
NOT been executed - unlike everything in src/domain and src/application,
which were run and tested live. Treat this layer as "ready to test", not
"tested", until you run it against a real Postgres instance.

Design notes carried over from the earlier schema-design session (see
your prior conversation about RLS + partitioning):
  - Every tenant-scoped table has tenant_id as a real, indexed column
    (not just implied by a partition key), so RLS policies can filter on
    it directly and a future migration to tenant-hash partitioning is a
    repartitioning job, not a schema rewrite.
  - UUIDs everywhere, soft deletes via deleted_at, audit timestamps on
    every table.
  - Time-partitioned tables (conversations, messages, analytics_events,
    audit_log_entries) are declared as such here; the actual partition
    DDL lives in the Alembic migration, not in the ORM model itself,
    since SQLAlchemy's ORM layer doesn't need to know about partitioning
    - Postgres handles routing transparently.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.sql import func

# Explicit naming convention so Alembic autogenerate produces stable,
# predictable constraint/index names instead of SQLAlchemy's default
# truncated-hash names - this matters once you have years of migrations.
_NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=_NAMING_CONVENTION)


class TimestampMixin:
    """created_at/updated_at on every table, server-side defaults so the
    DB clock is authoritative regardless of which app server's clock
    might be skewed."""

    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)


class SoftDeleteMixin:
    """deleted_at IS NULL is the "active row" predicate used everywhere
    soft deletes apply (knowledge documents, agents, etc - never used for
    audit_log_entries or analytics_events, which are append-only by design
    and have no delete path at all, soft or hard)."""

    deleted_at: Mapped[datetime | None] = mapped_column(nullable=True, default=None)
