import uuid
import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.unit.harness import build_harness

from src.application.interfaces import VectorRecord
from src.application.use_cases.chat.agent_tools import (
    CreateLeadTool,
    EscalateToHumanTool,
    SaveMemoryTool,
    SearchKnowledgeBaseTool,
)
from src.application.use_cases.chat.tool_registry import ToolExecutionContext, ToolRegistry
from src.application.use_cases.lead.lead_use_cases import CaptureLeadUseCase
from src.application.use_cases.memory.memory_use_cases import RememberFactUseCase
from src.domain.entities import (
    Agent,
    ModelConfig,
    SystemPromptConfig,
    Tenant,
    TenantStatus,
)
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


class TestCreateLeadTool(unittest.TestCase):
    def test_definition_shape(self):
        h = build_harness()
        capture_uc = CaptureLeadUseCase(h.lead_repo, h.agent_repo, h.analytics_repo)
        tool = CreateLeadTool(capture_uc, "mestri-ai")
        self.assertEqual(tool.definition.name, "create_lead")
        self.assertIn("type", tool.definition.parameters_schema)

    def test_execute_creates_lead(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))

        capture_uc = CaptureLeadUseCase(h.lead_repo, h.agent_repo, h.analytics_repo)
        tool = CreateLeadTool(capture_uc, "mestri-ai")
        ctx = ToolExecutionContext(
            tenant_id=tenant.id, agent_id=agent.id,
            external_user_identifier="session-1", conversation_id=str(uuid.uuid4()),
        )
        result = _run(tool.execute(ctx, {"contact_phone": "+919876543210", "contact_name": "Vaibhav"}))
        self.assertTrue(result.success)
        self.assertIn("Lead captured", result.result_content)

        leads = _run(h.lead_repo.list_by_tenant(tenant.id))
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0].contact_name, "Vaibhav")

    def test_execute_requires_contact_info(self):
        h = build_harness()
        tenant = _make_active_tenant()
        capture_uc = CaptureLeadUseCase(h.lead_repo, h.agent_repo, h.analytics_repo)
        tool = CreateLeadTool(capture_uc, "mestri-ai")
        ctx = ToolExecutionContext(tenant.id, tenant.id, "u1", "c1")  # agent_id unused for this validation path
        result = _run(tool.execute(ctx, {"notes": "interested but no contact"}))
        self.assertFalse(result.success)
        self.assertEqual(result.error, "missing_contact_info")


class TestSaveMemoryTool(unittest.TestCase):
    def test_execute_saves_fact(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))

        remember_uc = RememberFactUseCase(h.memory_repo, h.agent_repo, h.vector_store, h.llm_factory)
        tool = SaveMemoryTool(remember_uc, "mestri-ai")
        ctx = ToolExecutionContext(tenant.id, agent.id, "session-1", str(uuid.uuid4()))
        result = _run(tool.execute(ctx, {"key": "company_location", "value": "Hyderabad"}))
        self.assertTrue(result.success)
        self.assertIn("Remembered", result.result_content)

    def test_execute_requires_both_args(self):
        h = build_harness()
        tenant = _make_active_tenant()
        agent_id = tenant.id  # placeholder, not used since this fails before any lookup
        remember_uc = RememberFactUseCase(h.memory_repo, h.agent_repo, h.vector_store, h.llm_factory)
        tool = SaveMemoryTool(remember_uc, "mestri-ai")
        ctx = ToolExecutionContext(tenant.id, agent_id, "session-1", str(uuid.uuid4()))
        result = _run(tool.execute(ctx, {"key": "company_location"}))  # missing value
        self.assertFalse(result.success)
        self.assertEqual(result.error, "missing_arguments")


class TestSearchKnowledgeBaseTool(unittest.TestCase):
    def test_execute_finds_relevant_chunk(self):
        h = build_harness()
        tenant = _make_active_tenant()
        agent = _make_active_agent(tenant.id)
        provider = h.llm_factory.scripted(ModelProvider.CLAUDE)

        text = "Mason day rate in Hyderabad is between 900 and 1100 rupees."
        embedding = _run(provider.embed([text]))[0]
        _run(h.vector_store.upsert([
            VectorRecord(vector_id="doc1", tenant_id=tenant.id, agent_id=agent.id, embedding=embedding, text=text)
        ]))

        tool = SearchKnowledgeBaseTool(h.vector_store, provider.embed, "mestri-ai")
        ctx = ToolExecutionContext(tenant.id, agent.id, "session-1", str(uuid.uuid4()))
        result = _run(tool.execute(ctx, {"query": text}))
        self.assertTrue(result.success)
        self.assertIn("Mason day rate", result.result_content)

    def test_execute_no_hits_returns_helpful_message(self):
        h = build_harness()
        tenant = _make_active_tenant()
        agent = _make_active_agent(tenant.id)
        provider = h.llm_factory.scripted(ModelProvider.CLAUDE)
        tool = SearchKnowledgeBaseTool(h.vector_store, provider.embed, "mestri-ai")
        ctx = ToolExecutionContext(tenant.id, agent.id, "session-1", str(uuid.uuid4()))
        result = _run(tool.execute(ctx, {"query": "anything"}))
        self.assertTrue(result.success)
        self.assertIn("No relevant information", result.result_content)

    def test_execute_requires_query(self):
        h = build_harness()
        tenant = _make_active_tenant()
        agent = _make_active_agent(tenant.id)
        provider = h.llm_factory.scripted(ModelProvider.CLAUDE)
        tool = SearchKnowledgeBaseTool(h.vector_store, provider.embed, "mestri-ai")
        ctx = ToolExecutionContext(tenant.id, agent.id, "session-1", str(uuid.uuid4()))
        result = _run(tool.execute(ctx, {}))
        self.assertFalse(result.success)
        self.assertEqual(result.error, "missing_arguments")


class TestEscalateToHumanTool(unittest.TestCase):
    def test_execute_always_succeeds(self):
        h = build_harness()
        tenant = _make_active_tenant()
        agent = _make_active_agent(tenant.id)
        tool = EscalateToHumanTool()
        ctx = ToolExecutionContext(tenant.id, agent.id, "session-1", str(uuid.uuid4()))
        result = _run(tool.execute(ctx, {"reason": "angry customer"}))
        self.assertTrue(result.success)
        self.assertEqual(result.side_effect_summary["reason"], "angry customer")


class TestToolRegistryIntegration(unittest.TestCase):
    """Confirms all 4 tools register and dispatch correctly together via
    ToolRegistry, the same object ChatOrchestrationUseCase depends on."""

    def test_all_tools_dispatch_through_registry(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))

        capture_uc = CaptureLeadUseCase(h.lead_repo, h.agent_repo, h.analytics_repo)
        remember_uc = RememberFactUseCase(h.memory_repo, h.agent_repo, h.vector_store, h.llm_factory)
        provider = h.llm_factory.scripted(ModelProvider.CLAUDE)

        registry = ToolRegistry([
            CreateLeadTool(capture_uc, "mestri-ai"),
            SaveMemoryTool(remember_uc, "mestri-ai"),
            SearchKnowledgeBaseTool(h.vector_store, provider.embed, "mestri-ai"),
            EscalateToHumanTool(),
        ])
        self.assertEqual(len(registry.definitions()), 4)
        for name in ("create_lead", "save_memory", "search_knowledge_base", "escalate_to_human"):
            self.assertTrue(registry.has_tool(name))

        ctx = ToolExecutionContext(tenant.id, agent.id, "session-1", str(uuid.uuid4()))
        result = _run(registry.execute("create_lead", ctx, {"contact_phone": "+919876543210"}))
        self.assertTrue(result.success)

        result = _run(registry.execute("unknown_tool", ctx, {}))
        self.assertFalse(result.success)
        self.assertEqual(result.error, "unknown_tool")


if __name__ == "__main__":
    unittest.main(verbosity=2)
