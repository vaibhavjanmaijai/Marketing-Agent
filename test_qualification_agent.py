import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.unit.harness import build_harness

from src.application.dto.memory_dto import RecallMemoryRequestDTO, RememberFactRequestDTO
from src.application.use_cases.memory.memory_use_cases import (
    ForgetMemoryUseCase,
    RecallMemoryUseCase,
    RememberFactUseCase,
)
from src.domain.entities import Agent, MemoryType, ModelConfig, SystemPromptConfig, Tenant, TenantStatus
from src.domain.exceptions import EntityNotFoundError
from src.domain.value_objects import (
    AgentPersonality,
    AgentTone,
    BrandingConfig,
    KnowledgeDomain,
    ModelProvider,
)


def _run(coro):
    return asyncio.run(coro)


def _make_active_tenant():
    t = Tenant.create("Apna Mestri", "apna-mestri", BrandingConfig("Apna Mestri", "#112233", "#ffffff"))
    t.transition_to(TenantStatus.ACTIVE)
    return t


def _make_active_agent(tenant_id):
    agent = Agent.create(
        tenant_id, "Mestri AI", "mestri-ai",
        AgentPersonality(name="Mestri AI", tones=(AgentTone.PROFESSIONAL,), persona_description="Helper"),
        SystemPromptConfig(base_instructions="Help.", knowledge_domains=(KnowledgeDomain.CONSTRUCTION,)),
        ModelConfig(provider=ModelProvider.CLAUDE, model_name="claude-sonnet-4-6"),
    )
    agent.activate()
    return agent


class TestRememberFactUseCase(unittest.TestCase):
    def test_remember_new_fact(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))

        uc = RememberFactUseCase(h.memory_repo, h.agent_repo, h.vector_store, h.llm_factory)
        dto = _run(uc.execute(RememberFactRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", external_user_identifier="session-1",
            memory_type=MemoryType.FACT, key="company_location", value="Hyderabad",
        )))
        self.assertEqual(dto.value, "Hyderabad")

    def test_remember_same_key_updates_not_duplicates(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))

        uc = RememberFactUseCase(h.memory_repo, h.agent_repo, h.vector_store, h.llm_factory)
        first = _run(uc.execute(RememberFactRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", external_user_identifier="session-1",
            memory_type=MemoryType.PREFERENCE, key="contact_channel", value="WhatsApp",
        )))
        second = _run(uc.execute(RememberFactRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", external_user_identifier="session-1",
            memory_type=MemoryType.PREFERENCE, key="contact_channel", value="Email",
        )))
        self.assertEqual(first.id, second.id)
        self.assertEqual(second.value, "Email")

        items = _run(h.memory_repo.list_for_user(tenant.id, agent.id, "session-1"))
        self.assertEqual(len(items), 1)

    def test_unknown_agent_raises(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        uc = RememberFactUseCase(h.memory_repo, h.agent_repo, h.vector_store, h.llm_factory)
        with self.assertRaises(EntityNotFoundError):
            _run(uc.execute(RememberFactRequestDTO(
                tenant_id=tenant.id.value, agent_slug="nope", external_user_identifier="s1",
                memory_type=MemoryType.FACT, key="k", value="v",
            )))

    def test_remember_also_indexes_into_vector_store(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))

        uc = RememberFactUseCase(h.memory_repo, h.agent_repo, h.vector_store, h.llm_factory)
        dto = _run(uc.execute(RememberFactRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", external_user_identifier="session-1",
            memory_type=MemoryType.FACT, key="company_location", value="Hyderabad",
        )))
        # query the vector store with the embedding of the exact same text -> should hit
        provider = h.llm_factory.scripted(ModelProvider.CLAUDE)
        embedding = _run(provider.embed(["company_location: Hyderabad"]))[0]
        hits = _run(h.vector_store.query(tenant.id, agent.id, embedding, top_k=1))
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].vector_id, f"memory:{dto.id}")


class TestRecallMemoryUseCase(unittest.TestCase):
    def test_recall_filters_by_user_and_agent(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))

        remember_uc = RememberFactUseCase(h.memory_repo, h.agent_repo, h.vector_store, h.llm_factory)
        _run(remember_uc.execute(RememberFactRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", external_user_identifier="user-A",
            memory_type=MemoryType.FACT, key="loc", value="Hyderabad",
        )))
        _run(remember_uc.execute(RememberFactRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", external_user_identifier="user-B",
            memory_type=MemoryType.FACT, key="loc", value="Chennai",
        )))

        recall_uc = RecallMemoryUseCase(h.memory_repo, h.agent_repo)
        items_a = _run(recall_uc.execute(RecallMemoryRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", external_user_identifier="user-A",
        )))
        self.assertEqual(len(items_a), 1)
        self.assertEqual(items_a[0].value, "Hyderabad")


class TestForgetMemoryUseCase(unittest.TestCase):
    def test_forget_removes_from_both_stores(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))

        remember_uc = RememberFactUseCase(h.memory_repo, h.agent_repo, h.vector_store, h.llm_factory)
        dto = _run(remember_uc.execute(RememberFactRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", external_user_identifier="user-A",
            memory_type=MemoryType.FACT, key="loc", value="Hyderabad",
        )))

        forget_uc = ForgetMemoryUseCase(h.memory_repo, h.vector_store)
        _run(forget_uc.execute(tenant.id.value, dto.id, agent.id.value))

        recall_uc = RecallMemoryUseCase(h.memory_repo, h.agent_repo)
        items = _run(recall_uc.execute(RecallMemoryRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", external_user_identifier="user-A",
        )))
        self.assertEqual(len(items), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
