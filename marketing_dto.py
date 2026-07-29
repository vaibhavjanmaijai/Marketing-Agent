from __future__ import annotations

from dataclasses import dataclass, field

from src.domain.value_objects import ConversationChannel


@dataclass(frozen=True, slots=True)
class ChatRequestDTO:
    """
    Inbound shape for POST /chat. tenant_id is resolved by the auth
    middleware (from API key or JWT) before this DTO is built - it is
    never taken from client-supplied request body fields, precisely so a
    client can never claim to be a different tenant by editing JSON.
    """

    tenant_id: str
    agent_slug: str
    external_user_identifier: str
    message: str
    channel: ConversationChannel = ConversationChannel.API
    conversation_id: str | None = None  # resume existing conversation if provided
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ChatResponseDTO:
    conversation_id: str
    message_id: str
    reply: str
    model_used: str
    used_fallback_model: bool
    escalated: bool
    tool_calls_made: tuple[str, ...] = field(default_factory=tuple)
    retrieved_context_used: bool = False
