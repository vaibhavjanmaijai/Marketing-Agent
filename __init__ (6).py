"""
Pydantic v2 request/response schemas for POST /chat.

VERIFICATION NOTE: requires `pydantic>=2.8` and `fastapi`, not installable
in this sandbox (no network access). Written against the documented
Pydantic v2 API and reviewed by hand against the application-layer DTOs
they wrap (src/application/dto/chat_dto.py) field-for-field; not executed.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from src.domain.value_objects import ConversationChannel


class ChatRequestSchema(BaseModel):
    """
    tenant_id is deliberately NOT a field here - it's resolved server-side
    from the authenticated API key or JWT (see api_key_auth dependency),
    never trusted from the request body. This is the schema-level
    enforcement of the same rule ChatRequestDTO's docstring states at the
    application layer: a client can never claim to be a different tenant.
    """

    agent_slug: str = Field(..., min_length=1, max_length=100, examples=["mestri-ai"])
    external_user_identifier: str = Field(..., min_length=1, max_length=300)
    message: str = Field(..., min_length=1, max_length=10_000)
    channel: ConversationChannel = ConversationChannel.API
    conversation_id: str | None = Field(default=None, description="Resume an existing conversation")
    metadata: dict = Field(default_factory=dict)


class ChatResponseSchema(BaseModel):
    conversation_id: str
    message_id: str
    reply: str
    model_used: str
    used_fallback_model: bool
    escalated: bool
    tool_calls_made: list[str] = Field(default_factory=list)
    retrieved_context_used: bool = False
