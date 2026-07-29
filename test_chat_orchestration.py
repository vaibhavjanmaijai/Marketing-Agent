import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.unit.harness import build_harness

from src.application.dto.marketing_dto import (
    BulkGenerateCampaignRequestDTO,
    GenerateMarketingContentRequestDTO,
    GetContentCalendarRequestDTO,
    ScheduleContentRequestDTO,
)
from src.application.use_cases.marketing.marketing_use_cases import (
    BulkGenerateCampaignUseCase,
    GenerateMarketingContentUseCase,
    GetContentCalendarUseCase,
    ScheduleContentUseCase,
)
from src.domain.entities import Agent, ModelConfig, SystemPromptConfig, Tenant, TenantStatus
from src.domain.entities.content_piece import ContentStatus
from src.domain.value_objects import (
    AgentPersonality,
    AgentTone,
    BrandingConfig,
    KnowledgeDomain,
    ModelProvider,
    TenantId,
)
from agents.apna_mestri.marketing.agent_config import build_marketing_agent


def _run(coro):
    return asyncio.run(coro)


def _make_tenant():
    t = Tenant.create("Apna Mestri", "apna-mestri", BrandingConfig("Apna Mestri", "#C0392B", "#F4D03F"))
    t.transition_to(TenantStatus.ACTIVE)
    return t


class TestGenerateMarketingContentUseCase(unittest.TestCase):

    def test_generates_instagram_post(self):
        h = build_harness()
        tenant = _make_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = build_marketing_agent(tenant.id)
        agent.activate()
        _run(h.agent_repo.save(agent))

        # Script the LLM to return JSON content
        h.llm_factory.scripted(ModelProvider.CLAUDE).queue_text_response(
            '{"headline": "Monsoon is here!", "body": "Protect your home with Apna Mestri waterproofing. Book now!", '
            '"hashtags": ["#waterproofing", "#hyderabad", "#apnamestri"], '
            '"call_to_action": "Book now at apnamestri.com", '
            '"image_prompt": "Workers applying waterproofing to a roof during monsoon rain"}'
        )

        use_case = GenerateMarketingContentUseCase(
            content_repo=h.content_repo,
            agent_repo=h.agent_repo,
            analytics_repo=h.analytics_repo,
            llm_factory=h.llm_factory,
        )
        result = _run(use_case.execute(GenerateMarketingContentRequestDTO(
            tenant_id=tenant.id.value,
            agent_slug="apna-mestri-marketing",
            platform="instagram",
            content_type="post",
            topic="Monsoon waterproofing season is here",
            festival_or_season="Monsoon Season",
        )))

        self.assertEqual(result.platform, "instagram")
        self.assertIn("Monsoon", result.headline)
        self.assertEqual(result.festival_or_season, "Monsoon Season")
        self.assertGreater(len(result.hashtags), 0)

    def test_persists_content_piece_to_repository(self):
        h = build_harness()
        tenant = _make_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = build_marketing_agent(tenant.id)
        agent.activate()
        _run(h.agent_repo.save(agent))

        h.llm_factory.scripted(ModelProvider.CLAUDE).queue_text_response(
            '{"headline": "Diwali Special", "body": "Renovate for Diwali!", '
            '"hashtags": ["#diwali"], "call_to_action": "Call now", "image_prompt": "Diwali home renovation"}'
        )

        use_case = GenerateMarketingContentUseCase(
            content_repo=h.content_repo,
            agent_repo=h.agent_repo,
            analytics_repo=h.analytics_repo,
            llm_factory=h.llm_factory,
        )
        result = _run(use_case.execute(GenerateMarketingContentRequestDTO(
            tenant_id=tenant.id.value,
            agent_slug="apna-mestri-marketing",
            platform="facebook",
            content_type="post",
            topic="Diwali renovation campaign",
            campaign_name="diwali_2025",
        )))

        saved = _run(h.content_repo.list_by_tenant(tenant.id))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].campaign_name, "diwali_2025")

    def test_handles_non_json_llm_response_gracefully(self):
        """Falls back cleanly when LLM doesn't return JSON."""
        h = build_harness()
        tenant = _make_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = build_marketing_agent(tenant.id)
        agent.activate()
        _run(h.agent_repo.save(agent))

        h.llm_factory.scripted(ModelProvider.CLAUDE).queue_text_response(
            "Great summer sale! Book our painters today at apnamestri.com #painters #hyderabad"
        )

        use_case = GenerateMarketingContentUseCase(
            content_repo=h.content_repo,
            agent_repo=h.agent_repo,
            analytics_repo=h.analytics_repo,
            llm_factory=h.llm_factory,
        )
        result = _run(use_case.execute(GenerateMarketingContentRequestDTO(
            tenant_id=tenant.id.value,
            agent_slug="apna-mestri-marketing",
            platform="instagram",
            content_type="post",
            topic="Summer painting deals",
        )))
        # Should not crash, should still produce content
        self.assertIsNotNone(result.body)
        self.assertGreater(len(result.body), 0)

    def test_rejects_unknown_agent(self):
        from src.domain.exceptions import EntityNotFoundError
        h = build_harness()
        tenant = _make_tenant()
        _run(h.tenant_repo.save(tenant))

        use_case = GenerateMarketingContentUseCase(
            content_repo=h.content_repo,
            agent_repo=h.agent_repo,
            analytics_repo=h.analytics_repo,
            llm_factory=h.llm_factory,
        )
        with self.assertRaises(EntityNotFoundError):
            _run(use_case.execute(GenerateMarketingContentRequestDTO(
                tenant_id=tenant.id.value,
                agent_slug="nonexistent-agent",
                platform="instagram",
                content_type="post",
                topic="Test",
            )))


class TestBulkGenerateCampaignUseCase(unittest.TestCase):

    def test_generates_content_for_all_requested_platforms(self):
        h = build_harness()
        tenant = _make_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = build_marketing_agent(tenant.id)
        agent.activate()
        _run(h.agent_repo.save(agent))

        platforms = ["instagram", "facebook", "whatsapp_broadcast"]
        for _ in platforms:
            h.llm_factory.scripted(ModelProvider.CLAUDE).queue_text_response(
                '{"headline": "Ugadi Offer!", "body": "New year, new home. Book now!", '
                '"hashtags": ["#ugadi"], "call_to_action": "Book", "image_prompt": "Ugadi rangoli"}'
            )

        generate_uc = GenerateMarketingContentUseCase(
            content_repo=h.content_repo,
            agent_repo=h.agent_repo,
            analytics_repo=h.analytics_repo,
            llm_factory=h.llm_factory,
        )
        bulk_uc = BulkGenerateCampaignUseCase(generate_uc)

        result = _run(bulk_uc.execute(BulkGenerateCampaignRequestDTO(
            tenant_id=tenant.id.value,
            agent_slug="apna-mestri-marketing",
            campaign_name="ugadi_2025",
            topic="Ugadi special offers on construction services",
            target_audience="Hyderabad homeowners",
            platforms=platforms,
            festival_or_season="Ugadi",
        )))

        self.assertEqual(result.campaign_name, "ugadi_2025")
        self.assertEqual(result.total_pieces, 3)
        self.assertEqual(len(result.pieces), 3)

    def test_continues_even_if_one_platform_fails(self):
        """Bulk generation is best-effort - partial failures don't abort."""
        h = build_harness()
        tenant = _make_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = build_marketing_agent(tenant.id)
        agent.activate()
        _run(h.agent_repo.save(agent))

        from src.application.interfaces import LLMProviderError
        h.llm_factory.scripted(ModelProvider.CLAUDE).queue_failure(
            LLMProviderError(ModelProvider.CLAUDE, "rate limited")
        )
        h.llm_factory.scripted(ModelProvider.CLAUDE).queue_text_response(
            '{"headline": "FB post", "body": "Book now!", "hashtags": [], "call_to_action": "Book", "image_prompt": ""}'
        )

        generate_uc = GenerateMarketingContentUseCase(
            content_repo=h.content_repo,
            agent_repo=h.agent_repo,
            analytics_repo=h.analytics_repo,
            llm_factory=h.llm_factory,
        )
        bulk_uc = BulkGenerateCampaignUseCase(generate_uc)
        result = _run(bulk_uc.execute(BulkGenerateCampaignRequestDTO(
            tenant_id=tenant.id.value,
            agent_slug="apna-mestri-marketing",
            campaign_name="test",
            topic="Test",
            target_audience="test",
            platforms=["instagram", "facebook"],
        )))
        # At least one succeeded despite one failure
        self.assertGreaterEqual(result.total_pieces, 1)


class TestGetContentCalendarUseCase(unittest.TestCase):

    def test_returns_all_content_for_tenant(self):
        h = build_harness()
        tenant = _make_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = build_marketing_agent(tenant.id)
        agent.activate()
        _run(h.agent_repo.save(agent))

        # Generate 2 pieces
        for i in range(2):
            h.llm_factory.scripted(ModelProvider.CLAUDE).queue_text_response(
                f'{{"headline": "Post {i}", "body": "Content {i}", "hashtags": [], "call_to_action": "Book", "image_prompt": ""}}'
            )

        gen_uc = GenerateMarketingContentUseCase(
            content_repo=h.content_repo,
            agent_repo=h.agent_repo,
            analytics_repo=h.analytics_repo,
            llm_factory=h.llm_factory,
        )
        for i in range(2):
            _run(gen_uc.execute(GenerateMarketingContentRequestDTO(
                tenant_id=tenant.id.value,
                agent_slug="apna-mestri-marketing",
                platform="instagram",
                content_type="post",
                topic=f"Topic {i}",
            )))

        cal_uc = GetContentCalendarUseCase(h.content_repo)
        result = _run(cal_uc.execute(GetContentCalendarRequestDTO(tenant_id=tenant.id.value)))
        self.assertEqual(len(result), 2)

    def test_filters_by_platform(self):
        h = build_harness()
        tenant = _make_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = build_marketing_agent(tenant.id)
        agent.activate()
        _run(h.agent_repo.save(agent))

        for platform in ["instagram", "facebook", "linkedin"]:
            h.llm_factory.scripted(ModelProvider.CLAUDE).queue_text_response(
                f'{{"headline": "{platform}", "body": "Content for {platform}", "hashtags": [], "call_to_action": "Book", "image_prompt": ""}}'
            )

        gen_uc = GenerateMarketingContentUseCase(
            content_repo=h.content_repo,
            agent_repo=h.agent_repo,
            analytics_repo=h.analytics_repo,
            llm_factory=h.llm_factory,
        )
        for platform in ["instagram", "facebook", "linkedin"]:
            _run(gen_uc.execute(GenerateMarketingContentRequestDTO(
                tenant_id=tenant.id.value,
                agent_slug="apna-mestri-marketing",
                platform=platform,
                content_type="post",
                topic="Test",
            )))

        cal_uc = GetContentCalendarUseCase(h.content_repo)
        insta_only = _run(cal_uc.execute(GetContentCalendarRequestDTO(
            tenant_id=tenant.id.value, platform="instagram"
        )))
        self.assertEqual(len(insta_only), 1)
        self.assertEqual(insta_only[0].platform, "instagram")


class TestMarketingAgentConfig(unittest.TestCase):

    def test_marketing_agent_builds_correctly(self):
        agent = build_marketing_agent(TenantId.generate())
        self.assertEqual(agent.slug, "apna-mestri-marketing")
        self.assertEqual(agent.model_config_.temperature, 0.85)

    def test_marketing_agent_has_correct_knowledge_domains(self):
        agent = build_marketing_agent(TenantId.generate())
        domains = set(agent.system_prompt_config.knowledge_domains)
        self.assertIn(KnowledgeDomain.MARKETING_CONTENT, domains)
        self.assertIn(KnowledgeDomain.CONSTRUCTION, domains)

    def test_campaign_templates_are_valid(self):
        from agents.apna_mestri.marketing.agent_config import CAMPAIGN_TEMPLATES
        self.assertIn("monsoon_waterproofing", CAMPAIGN_TEMPLATES)
        self.assertIn("diwali_renovation", CAMPAIGN_TEMPLATES)
        for name, tmpl in CAMPAIGN_TEMPLATES.items():
            self.assertIn("topic", tmpl, f"Template {name} missing 'topic'")


if __name__ == "__main__":
    unittest.main(verbosity=2)
