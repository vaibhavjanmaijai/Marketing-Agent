from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.entities import Conversation, ConversationStatus, Message, MessageRole
from src.domain.repositories import ConversationRepository
from src.domain.value_objects import AgentId, ConversationChannel, ConversationId, TenantId
from src.infrastructure.persistence.postgres.models import ConversationModel, MessageModel


def _message_to_entity(row: MessageModel) -> Message:
    return Message(
        id=str(row.id),
        conversation_id=ConversationId(str(row.conversation_id)),
        role=MessageRole(row.role),
        content=row.content,
        created_at=row.created_at,
        tool_name=row.tool_name,
        tool_input=row.tool_input,
        tokens_used=row.tokens_used,
        model_used=row.model_used,
        metadata=dict(row.metadata_json or {}),
    )


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except (ValueError, AttributeError):
        return False


def _message_to_row(message: Message, tenant_id: TenantId) -> MessageModel:
    return MessageModel(
        id=uuid.UUID(message.id) if _is_uuid(message.id) else uuid.uuid4(),
        conversation_id=uuid.UUID(message.conversation_id.value),
        tenant_id=uuid.UUID(tenant_id.value),
        role=message.role.value,
        content=message.content,
        created_at=message.created_at,
        tool_name=message.tool_name,
        tool_input=message.tool_input,
        tokens_used=message.tokens_used,
        model_used=message.model_used,
        metadata_json=dict(message.metadata),
    )


def _conversation_to_entity(row: ConversationModel, messages: list[Message]) -> Conversation:
    return Conversation(
        id=ConversationId(str(row.id)),
        tenant_id=TenantId(str(row.tenant_id)),
        agent_id=AgentId(str(row.agent_id)),
        channel=ConversationChannel(row.channel),
        status=ConversationStatus(row.status),
        external_user_identifier=row.external_user_identifier,
        created_at=row.created_at,
        updated_at=row.updated_at,
        end_user_id=None,
        title=row.title,
        messages=messages,
        metadata=dict(row.metadata_json or {}),
    )


def _apply_conversation_to_row(conversation: Conversation, row: ConversationModel) -> None:
    row.id = uuid.UUID(conversation.id.value)
    row.tenant_id = uuid.UUID(conversation.tenant_id.value)
    row.agent_id = uuid.UUID(conversation.agent_id.value)
    row.channel = conversation.channel.value
    row.status = conversation.status.value
    row.external_user_identifier = conversation.external_user_identifier
    row.title = conversation.title
    row.metadata_json = dict(conversation.metadata)


class SqlAlchemyConversationRepository(ConversationRepository):
    """
    `save()` persists the Conversation aggregate's own fields (status,
    title, metadata) but deliberately does NOT touch existing message rows
    - messages are immutable and append-only, so the only message write
    path is `append_message()`. This split avoids the classic ORM trap of
    a naive "save the whole aggregate" implementation accidentally
    re-writing or duplicating every message on every save.
    """

    #: Cap on how many recent messages get hydrated into the in-memory
    #: Conversation.messages list when reading a conversation back - the
    #: domain layer's own windowing (Conversation.recent_messages) only
    #: ever needs a bounded recent window, not full history, for chat
    #: orchestration; full history is available via list/pagination if
    #: an admin view ever needs it.
    _MESSAGE_HYDRATION_LIMIT = 200

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, conversation: Conversation) -> None:
        row = await self._session.get(ConversationModel, uuid.UUID(conversation.id.value))
        if row is None:
            row = ConversationModel()
            self._session.add(row)
        _apply_conversation_to_row(conversation, row)
        await self._session.flush()

    async def append_message(self, tenant_id: TenantId, message: Message) -> None:
        convo_row = await self._session.get(ConversationModel, uuid.UUID(message.conversation_id.value))
        if convo_row is None or convo_row.tenant_id != uuid.UUID(tenant_id.value):
            raise ValueError(
                f"Cannot append message: conversation {message.conversation_id} "
                f"not found for tenant {tenant_id}."
            )
        self._session.add(_message_to_row(message, tenant_id))
        convo_row.updated_at = func.now()
        await self._session.flush()

    async def get_by_id(self, conversation_id: ConversationId, tenant_id: TenantId) -> Conversation | None:
        row = await self._session.get(ConversationModel, uuid.UUID(conversation_id.value))
        if row is None or row.tenant_id != uuid.UUID(tenant_id.value):
            return None
        messages = await self._load_recent_messages(row.id)
        return _conversation_to_entity(row, messages)

    async def get_active_for_external_user(
        self, tenant_id: TenantId, agent_id: AgentId, external_user_identifier: str
    ) -> Conversation | None:
        stmt = (
            select(ConversationModel)
            .where(
                ConversationModel.tenant_id == uuid.UUID(tenant_id.value),
                ConversationModel.agent_id == uuid.UUID(agent_id.value),
                ConversationModel.external_user_identifier == external_user_identifier,
                ConversationModel.status == ConversationStatus.OPEN.value,
            )
            .order_by(ConversationModel.updated_at.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        if row is None:
            return None
        messages = await self._load_recent_messages(row.id)
        return _conversation_to_entity(row, messages)

    async def list_by_tenant(
        self,
        tenant_id: TenantId,
        agent_id: AgentId | None = None,
        since: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Conversation]:
        stmt = select(ConversationModel).where(ConversationModel.tenant_id == uuid.UUID(tenant_id.value))
        if agent_id is not None:
            stmt = stmt.where(ConversationModel.agent_id == uuid.UUID(agent_id.value))
        if since is not None:
            stmt = stmt.where(ConversationModel.created_at >= since)
        stmt = stmt.order_by(ConversationModel.created_at.desc()).limit(limit).offset(offset)

        result = await self._session.execute(stmt)
        rows = result.scalars().all()
        # Listing views don't need full message hydration per conversation
        # (that would be N+1 query explosion) - messages are empty here;
        # callers needing message detail use get_by_id for a specific one.
        return [_conversation_to_entity(row, []) for row in rows]

    async def count_since(self, tenant_id: TenantId, since: datetime) -> int:
        stmt = select(func.count(ConversationModel.id)).where(
            ConversationModel.tenant_id == uuid.UUID(tenant_id.value),
            ConversationModel.created_at >= since,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one()

    async def _load_recent_messages(self, conversation_id: uuid.UUID) -> list[Message]:
        stmt = (
            select(MessageModel)
            .where(MessageModel.conversation_id == conversation_id)
            .order_by(MessageModel.created_at.desc())
            .limit(self._MESSAGE_HYDRATION_LIMIT)
        )
        result = await self._session.execute(stmt)
        rows = list(result.scalars().all())
        rows.reverse()  # oldest-first, matching the in-memory fake's ordering contract
        return [_message_to_entity(row) for row in rows]
