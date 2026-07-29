from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ARRAY, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.persistence.postgres.models.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class LeadModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "leads"
    __table_args__ = (
        Index("ix_leads_tenant_agent_status", "tenant_id", "agent_id", "status"),
        Index("ix_leads_tenant_email", "tenant_id", "contact_email"),
        Index("ix_leads_tenant_phone", "tenant_id", "contact_phone"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="new")
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    notes: Mapped[str] = mapped_column(nullable=False, default="")
    qualification_data: Mapped[dict] = mapped_column(nullable=False, default=dict)
    source_conversation_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    assigned_to_user_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(50)), nullable=False, default=list)
    metadata_json: Mapped[dict] = mapped_column(nullable=False, default=dict)


class KnowledgeDocumentModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        Index("ix_knowledge_documents_tenant_agent", "tenant_id", "agent_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    domain: Mapped[str] = mapped_column(String(50), nullable=False)
    raw_content: Mapped[str] = mapped_column(nullable=False)
    index_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    chunk_ids: Mapped[list[str]] = mapped_column(ARRAY(String(200)), nullable=False, default=list)
    source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    file_storage_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    indexing_error: Mapped[str | None] = mapped_column(nullable=True)
    metadata_json: Mapped[dict] = mapped_column(nullable=False, default=dict)


class LongTermMemoryItemModel(Base):
    """
    Uses a string PK (matching the domain entity's `id: str`, generated as
    uuid4().hex by the use case) rather than UUIDPrimaryKeyMixin's
    uuid.UUID column type, since LongTermMemoryItem.id is plain str in the
    domain layer - keeping the column type aligned avoids a translation
    layer bug where comparisons silently fail between str and UUID.
    """

    __tablename__ = "long_term_memory_items"
    __table_args__ = (
        Index(
            "ix_memory_tenant_agent_user_key",
            "tenant_id", "agent_id", "external_user_identifier", "key",
            unique=True,
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    external_user_identifier: Mapped[str] = mapped_column(String(300), nullable=False)
    memory_type: Mapped[str] = mapped_column(String(30), nullable=False)
    key: Mapped[str] = mapped_column(String(200), nullable=False)
    value: Mapped[str] = mapped_column(nullable=False)
    confidence: Mapped[float] = mapped_column(nullable=False, default=1.0)
    created_at: Mapped[datetime] = mapped_column(nullable=False)
    updated_at: Mapped[datetime] = mapped_column(nullable=False)
    source_conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    embedding_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)


class ApiKeyModel(Base):
    __tablename__ = "api_keys"
    __table_args__ = (
        Index("ix_api_keys_key_hash", "key_hash", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(30), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(String(30)), nullable=False)
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(nullable=True)


class AnalyticsEventModel(Base):
    """Append-only, time-partitioned, no updated_at by design - matches
    the immutable AnalyticsEvent domain entity exactly."""

    __tablename__ = "analytics_events"
    __table_args__ = (
        Index("ix_analytics_tenant_type_occurred", "tenant_id", "event_type", "occurred_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    properties: Mapped[dict] = mapped_column(nullable=False, default=dict)


class AuditLogEntryModel(Base):
    """Append-only audit trail - no update or delete path exposed at the
    repository layer, by design (see AuditLogRepository's abstract
    methods: only `add` and list/read methods exist)."""

    __tablename__ = "audit_log_entries"
    __table_args__ = (
        Index("ix_audit_tenant_occurred", "tenant_id", "occurred_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_api_key_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(50), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)
    details: Mapped[dict] = mapped_column(nullable=False, default=dict)
