from __future__ import annotations

from dataclasses import dataclass

from src.domain.entities import MemoryType


@dataclass(frozen=True, slots=True)
class RememberFactRequestDTO:
    tenant_id: str
    agent_slug: str
    external_user_identifier: str
    memory_type: MemoryType
    key: str
    value: str
    confidence: float = 1.0
    source_conversation_id: str | None = None


@dataclass(frozen=True, slots=True)
class MemoryItemDTO:
    id: str
    memory_type: MemoryType
    key: str
    value: str
    confidence: float
    updated_at: str


@dataclass(frozen=True, slots=True)
class RecallMemoryRequestDTO:
    tenant_id: str
    agent_slug: str
    external_user_identifier: str
    memory_type: MemoryType | None = None
