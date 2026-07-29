from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from src.domain.exceptions import InvariantViolationError
from src.domain.value_objects import AgentId, TenantId


class MemoryType(str, Enum):
    FACT = "fact"               # "User's company is based in Hyderabad"
    PREFERENCE = "preference"   # "Prefers WhatsApp over email"
    HISTORY_SUMMARY = "history_summary"  # Summarized prior conversation
    UNRESOLVED_ISSUE = "unresolved_issue"


@dataclass(slots=True)
class LongTermMemoryItem:
    """
    A single durable memory fact about an end-user, scoped to
    (tenant_id, agent_id, external_user_identifier) so memory never leaks
    across tenants or even across agents within the same tenant unless
    explicitly shared.

    This is distinct from Conversation.messages (short-term, windowed
    recall) - long-term memory survives conversation closure and is
    retrieved by semantic similarity (via Pinecone) plus structured key
    lookup, then injected into the agent's context at the start of a new
    conversation.
    """

    id: str
    tenant_id: TenantId
    agent_id: AgentId
    external_user_identifier: str
    memory_type: MemoryType
    key: str
    value: str
    confidence: float
    created_at: datetime
    updated_at: datetime
    source_conversation_id: str | None = None
    embedding_id: str | None = None  # Pinecone vector id, if embedded
    expires_at: datetime | None = None

    def __post_init__(self) -> None:
        if not (0.0 <= self.confidence <= 1.0):
            raise InvariantViolationError("LongTermMemoryItem.confidence must be in [0.0, 1.0].")
        if not self.key.strip():
            raise InvariantViolationError("LongTermMemoryItem.key cannot be empty.")
        if not self.value.strip():
            raise InvariantViolationError("LongTermMemoryItem.value cannot be empty.")

    @staticmethod
    def create(
        tenant_id: TenantId,
        agent_id: AgentId,
        external_user_identifier: str,
        memory_type: MemoryType,
        key: str,
        value: str,
        confidence: float = 1.0,
        source_conversation_id: str | None = None,
    ) -> "LongTermMemoryItem":
        import uuid

        now = datetime.now(timezone.utc)
        return LongTermMemoryItem(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            agent_id=agent_id,
            external_user_identifier=external_user_identifier,
            memory_type=memory_type,
            key=key,
            value=value,
            confidence=confidence,
            created_at=now,
            updated_at=now,
            source_conversation_id=source_conversation_id,
        )

    @property
    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        return datetime.now(timezone.utc) >= self.expires_at

    def reinforce(self, new_confidence: float) -> None:
        """Called when the same fact is observed again - raises confidence
        rather than creating a duplicate memory row."""
        self.confidence = max(self.confidence, new_confidence)
        self.updated_at = datetime.now(timezone.utc)

    def update_value(self, new_value: str, confidence: float = 1.0) -> None:
        self.value = new_value
        self.confidence = confidence
        self.updated_at = datetime.now(timezone.utc)
