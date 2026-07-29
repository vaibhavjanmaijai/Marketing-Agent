from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.entities import Agent, AgentStatus, ModelConfig, SystemPromptConfig
from src.domain.repositories import AgentRepository
from src.domain.value_objects import (
    AgentId,
    AgentPersonality,
    AgentTone,
    KnowledgeDomain,
    ModelProvider,
    TenantId,
)
from src.infrastructure.persistence.postgres.models import AgentModel


def _to_entity(row: AgentModel) -> Agent:
    personality = AgentPersonality(
        name=row.personality_name,
        tones=tuple(AgentTone(t) for t in row.personality_tones),
        persona_description=row.personality_description,
        forbidden_topics=tuple(row.personality_forbidden_topics or ()),
        escalation_instructions=row.personality_escalation_instructions,
        language_style_notes=row.personality_language_notes,
    )
    prompt_config = SystemPromptConfig(
        base_instructions=row.base_instructions,
        knowledge_domains=tuple(KnowledgeDomain(d) for d in row.knowledge_domains),
        refuse_outside_domain=row.refuse_outside_domain,
        out_of_domain_response=row.out_of_domain_response,
        capabilities_summary=row.capabilities_summary,
    )
    model_config_ = ModelConfig(
        provider=ModelProvider(row.model_provider),
        model_name=row.model_name,
        temperature=row.model_temperature,
        max_output_tokens=row.model_max_output_tokens,
        top_p=row.model_top_p,
    )
    fallback_model_config = None
    if row.fallback_model_provider and row.fallback_model_name:
        fallback_model_config = ModelConfig(
            provider=ModelProvider(row.fallback_model_provider),
            model_name=row.fallback_model_name,
            temperature=row.fallback_model_temperature or 0.4,
            max_output_tokens=row.fallback_model_max_output_tokens or 1024,
            top_p=row.fallback_model_top_p or 0.95,
        )

    return Agent(
        id=AgentId(str(row.id)),
        tenant_id=TenantId(str(row.tenant_id)),
        name=row.name,
        slug=row.slug,
        personality=personality,
        system_prompt_config=prompt_config,
        model_config_=model_config_,
        status=AgentStatus(row.status),
        created_at=row.created_at,
        updated_at=row.updated_at,
        fallback_model_config=fallback_model_config,
        metadata=dict(row.metadata_json or {}),
    )


def _apply_entity_to_row(agent: Agent, row: AgentModel) -> None:
    row.id = uuid.UUID(agent.id.value)
    row.tenant_id = uuid.UUID(agent.tenant_id.value)
    row.name = agent.name
    row.slug = agent.slug
    row.status = agent.status.value

    p = agent.personality
    row.personality_name = p.name
    row.personality_tones = [t.value for t in p.tones]
    row.personality_description = p.persona_description
    row.personality_forbidden_topics = list(p.forbidden_topics)
    row.personality_escalation_instructions = p.escalation_instructions
    row.personality_language_notes = p.language_style_notes

    spc = agent.system_prompt_config
    row.base_instructions = spc.base_instructions
    row.knowledge_domains = [d.value for d in spc.knowledge_domains]
    row.refuse_outside_domain = spc.refuse_outside_domain
    row.out_of_domain_response = spc.out_of_domain_response
    row.capabilities_summary = spc.capabilities_summary

    mc = agent.model_config_
    row.model_provider = mc.provider.value
    row.model_name = mc.model_name
    row.model_temperature = mc.temperature
    row.model_max_output_tokens = mc.max_output_tokens
    row.model_top_p = mc.top_p

    if agent.fallback_model_config is not None:
        fmc = agent.fallback_model_config
        row.fallback_model_provider = fmc.provider.value
        row.fallback_model_name = fmc.model_name
        row.fallback_model_temperature = fmc.temperature
        row.fallback_model_max_output_tokens = fmc.max_output_tokens
        row.fallback_model_top_p = fmc.top_p
    else:
        row.fallback_model_provider = None
        row.fallback_model_name = None
        row.fallback_model_temperature = None
        row.fallback_model_max_output_tokens = None
        row.fallback_model_top_p = None

    row.metadata_json = dict(agent.metadata)


class SqlAlchemyAgentRepository(AgentRepository):

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, agent: Agent) -> None:
        row = await self._session.get(AgentModel, uuid.UUID(agent.id.value))
        if row is None:
            row = AgentModel()
            self._session.add(row)
        _apply_entity_to_row(agent, row)
        await self._session.flush()

    async def get_by_id(self, agent_id: AgentId, tenant_id: TenantId) -> Agent | None:
        row = await self._session.get(AgentModel, uuid.UUID(agent_id.value))
        if row is None or row.tenant_id != uuid.UUID(tenant_id.value):
            return None
        return _to_entity(row)

    async def get_by_slug(self, slug: str, tenant_id: TenantId) -> Agent | None:
        stmt = select(AgentModel).where(
            AgentModel.slug == slug, AgentModel.tenant_id == uuid.UUID(tenant_id.value)
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        return _to_entity(row) if row is not None else None

    async def list_by_tenant(self, tenant_id: TenantId) -> list[Agent]:
        stmt = (
            select(AgentModel)
            .where(AgentModel.tenant_id == uuid.UUID(tenant_id.value))
            .order_by(AgentModel.created_at)
        )
        result = await self._session.execute(stmt)
        return [_to_entity(row) for row in result.scalars().all()]

    async def count_active_by_tenant(self, tenant_id: TenantId) -> int:
        stmt = select(func.count(AgentModel.id)).where(
            AgentModel.tenant_id == uuid.UUID(tenant_id.value),
            AgentModel.status == AgentStatus.ACTIVE.value,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one()
