from __future__ import annotations

import uuid

from sqlalchemy import ARRAY, JSON, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.persistence.postgres.models.base import (
    Base,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)


class UserModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    tenant_id is nullable ONLY for SUPER_ADMIN rows - this mirrors the
    domain entity's own invariant (User.__post_init__) and is additionally
    enforced by a CHECK constraint in the migration:
      CHECK ((role = 'super_admin') = (tenant_id IS NULL))
    so the invariant holds even for writes that bypass the application
    layer (manual SQL, a future admin tool, etc).
    """

    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_tenant_email", "tenant_id", "email", unique=True),
    )

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(300), nullable=False)
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)
    last_login_at: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class AgentModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    The configured AI agent. Personality/prompt/model config are flattened
    into queryable columns where an admin dashboard might filter/sort on
    them (status, provider), with the bulkier structured pieces
    (personality, knowledge_domains, tones) as JSON - this matches how
    the domain value objects (AgentPersonality, SystemPromptConfig) are
    structured, so the repository mapping is a near 1:1 field translation
    rather than a re-modeling exercise.
    """

    __tablename__ = "agents"
    __table_args__ = (
        Index("ix_agents_tenant_slug", "tenant_id", "slug", unique=True),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")

    personality_name: Mapped[str] = mapped_column(String(200), nullable=False)
    personality_tones: Mapped[list[str]] = mapped_column(ARRAY(String(30)), nullable=False)
    personality_description: Mapped[str] = mapped_column(String(2000), nullable=False)
    personality_forbidden_topics: Mapped[list[str]] = mapped_column(
        ARRAY(String(200)), nullable=False, default=list
    )
    personality_escalation_instructions: Mapped[str] = mapped_column(
        String(2000), nullable=False, default=""
    )
    personality_language_notes: Mapped[str] = mapped_column(String(1000), nullable=False, default="")

    base_instructions: Mapped[str] = mapped_column(String(8000), nullable=False)
    knowledge_domains: Mapped[list[str]] = mapped_column(ARRAY(String(50)), nullable=False)
    refuse_outside_domain: Mapped[bool] = mapped_column(nullable=False, default=True)
    out_of_domain_response: Mapped[str] = mapped_column(String(1000), nullable=False)
    capabilities_summary: Mapped[str] = mapped_column(String(2000), nullable=False, default="")

    model_provider: Mapped[str] = mapped_column(String(20), nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_temperature: Mapped[float] = mapped_column(nullable=False, default=0.4)
    model_max_output_tokens: Mapped[int] = mapped_column(nullable=False, default=1024)
    model_top_p: Mapped[float] = mapped_column(nullable=False, default=0.95)

    fallback_model_provider: Mapped[str | None] = mapped_column(String(20), nullable=True)
    fallback_model_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    fallback_model_temperature: Mapped[float | None] = mapped_column(nullable=True)
    fallback_model_max_output_tokens: Mapped[int | None] = mapped_column(nullable=True)
    fallback_model_top_p: Mapped[float | None] = mapped_column(nullable=True)

    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
