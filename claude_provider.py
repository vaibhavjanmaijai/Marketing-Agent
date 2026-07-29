from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.persistence.postgres.models.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class ConversationModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    Range-partitioned on created_at at the Postgres level (see the
    migration) for V1, with tenant_id as a normal indexed column inside
    each partition - per the partitioning strategy from the earlier
    schema-design session, this keeps a future migration to tenant-hash
    partitioning a repartitioning job rather than a schema rewrite, since
    RLS policies, FKs, and indexes here are already tenant-aware.
    """

    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_tenant_agent_external_user", "tenant_id", "agent_id", "external_user_identifier"),
        Index("ix_conversations_tenant_created_at", "tenant_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    external_user_identifier: Mapped[str] = mapped_column(String(300), nullable=False)
    end_user_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(nullable=False, default=dict)


class MessageModel(UUIDPrimaryKeyMixin, Base):
    """
    Messages are append-only and immutable once written (matching the
    domain Message entity's frozen dataclass) - no updated_at, no
    TimestampMixin, just created_at. Range-partitioned on created_at,
    same rationale as ConversationModel.
    """

    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_conversation_created_at", "conversation_id", "created_at"),
        Index("ix_messages_tenant_id", "tenant_id"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(nullable=False)
    tool_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tool_input: Mapped[dict | None] = mapped_column(nullable=True)
    tokens_used: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model_used: Mapped[str | None] = mapped_column(String(100), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(nullable=False, default=dict)
