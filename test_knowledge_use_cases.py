import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.unit.harness import build_harness

from src.application.dto.content_dto import ContentType, GenerateContentRequestDTO
from src.application.dto.lead_dto import CaptureLeadRequestDTO
from src.application.dto.messaging_automation_dto import (
    EmailTemplate,
    SendFollowUpEmailRequestDTO,
    SendWhatsAppFollowUpRequestDTO,
    WhatsAppTemplate,
)
from src.application.use_cases.content.content_use_cases import GenerateContentUseCase
from src.application.use_cases.email.email_use_cases import SendFollowUpEmailUseCase
from src.application.use_cases.lead.lead_use_cases import CaptureLeadUseCase
from src.application.use_cases.whatsapp.whatsapp_use_cases import SendWhatsAppFollowUpUseCase
from src.domain.entities import (
    Agent,
    LeadSource,
    ModelConfig,
    SystemPromptConfig,
    Tenant,
    TenantStatus,
    User,
)
from src.domain.exceptions import AuthorizationError, InvariantViolationError
from src.domain.value_objects import (
    AgentPersonality,
    AgentTone,
    BrandingConfig,
    Email,
    KnowledgeDomain,
    ModelProvider,
    UserRole,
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
        AgentPersonality(name="Mestri AI", tones=(AgentTone.PROFESSIONAL, AgentTone.FRIENDLY), persona_description="Helper"),
        SystemPromptConfig(base_instructions="Help.", knowledge_domains=(KnowledgeDomain.CONSTRUCTION,)),
        ModelConfig(provider=ModelProvider.CLAUDE, model_name="claude-sonnet-4-6"),
    )
    agent.activate()
    return agent


def _make_admin(tenant_id, h):
    hashed = h.password_hasher.hash("Pass123!")
    return User.create(Email("admin@apnamestri.com"), "Admin", UserRole.TENANT_ADMIN, hashed, tenant_id)


def _make_viewer(tenant_id, h):
    hashed = h.password_hasher.hash("Pass123!")
    return User.create(Email("viewer@apnamestri.com"), "Viewer", UserRole.TENANT_VIEWER, hashed, tenant_id)


class TestGenerateContentUseCase(unittest.TestCase):
    def test_generates_social_media_post(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))
        admin = _make_admin(tenant.id, h)

        h.llm_factory.scripted(ModelProvider.CLAUDE).queue_text_response(
            "Need reliable masons in Hyderabad? Apna Mestri connects you with vetted "
            "construction labour in minutes. #Hyderabad #Construction"
        )

        uc = GenerateContentUseCase(h.agent_repo, h.llm_factory, h.analytics_repo)
        result = _run(uc.execute(GenerateContentRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai",
            content_type=ContentType.SOCIAL_MEDIA_POST, topic="Hiring masons in Hyderabad",
        ), acting_user=admin))

        self.assertIn("Apna Mestri", result.body)
        self.assertGreater(result.word_count, 0)

        # the system prompt sent to the LLM should reflect agent tone/persona
        sent_request = h.llm_factory.scripted(ModelProvider.CLAUDE).received_requests[-1]
        self.assertIn("professional", sent_request.system_prompt.lower())

    def test_viewer_cannot_generate_content(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))
        viewer = _make_viewer(tenant.id, h)

        uc = GenerateContentUseCase(h.agent_repo, h.llm_factory, h.analytics_repo)
        with self.assertRaises(AuthorizationError):
            _run(uc.execute(GenerateContentRequestDTO(
                tenant_id=tenant.id.value, agent_slug="mestri-ai",
                content_type=ContentType.BLOG_POST, topic="X",
            ), acting_user=viewer))


class TestSendFollowUpEmailUseCase(unittest.TestCase):
    def test_sends_templated_follow_up(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))
        admin = _make_admin(tenant.id, h)

        capture_uc = CaptureLeadUseCase(h.lead_repo, h.agent_repo, h.analytics_repo)
        lead = _run(capture_uc.execute(CaptureLeadRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", source=LeadSource.CHAT_WIDGET,
            contact_email="vaibhav@example.com", contact_name="Vaibhav",
        )))

        uc = SendFollowUpEmailUseCase(h.lead_repo, h.agent_repo, h.email_sender, h.analytics_repo)
        result = _run(uc.execute(SendFollowUpEmailRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", lead_id=lead.id,
            template=EmailTemplate.LEAD_FOLLOW_UP,
        ), acting_user=admin))

        self.assertTrue(result.success)
        self.assertEqual(len(h.email_sender.sent), 1)
        sent = h.email_sender.sent[0]
        self.assertEqual(sent.to_email, "vaibhav@example.com")
        self.assertIn("Vaibhav", sent.text_body)
        self.assertIn("Mestri AI", sent.text_body)

    def test_lead_without_email_rejected(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))
        admin = _make_admin(tenant.id, h)

        capture_uc = CaptureLeadUseCase(h.lead_repo, h.agent_repo, h.analytics_repo)
        lead = _run(capture_uc.execute(CaptureLeadRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", source=LeadSource.CHAT_WIDGET,
            contact_phone="+919876543210",  # no email
        )))

        uc = SendFollowUpEmailUseCase(h.lead_repo, h.agent_repo, h.email_sender, h.analytics_repo)
        with self.assertRaises(InvariantViolationError):
            _run(uc.execute(SendFollowUpEmailRequestDTO(
                tenant_id=tenant.id.value, agent_slug="mestri-ai", lead_id=lead.id,
                template=EmailTemplate.LEAD_FOLLOW_UP,
            ), acting_user=admin))

    def test_custom_template_requires_subject_and_body(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))
        admin = _make_admin(tenant.id, h)

        capture_uc = CaptureLeadUseCase(h.lead_repo, h.agent_repo, h.analytics_repo)
        lead = _run(capture_uc.execute(CaptureLeadRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", source=LeadSource.CHAT_WIDGET,
            contact_email="x@example.com",
        )))

        uc = SendFollowUpEmailUseCase(h.lead_repo, h.agent_repo, h.email_sender, h.analytics_repo)
        with self.assertRaises(InvariantViolationError):
            _run(uc.execute(SendFollowUpEmailRequestDTO(
                tenant_id=tenant.id.value, agent_slug="mestri-ai", lead_id=lead.id,
                template=EmailTemplate.CUSTOM,
            ), acting_user=admin))


class TestSendWhatsAppFollowUpUseCase(unittest.TestCase):
    def test_sends_templated_whatsapp_message(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))
        admin = _make_admin(tenant.id, h)

        capture_uc = CaptureLeadUseCase(h.lead_repo, h.agent_repo, h.analytics_repo)
        lead = _run(capture_uc.execute(CaptureLeadRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", source=LeadSource.CHAT_WIDGET,
            contact_phone="+919876543210", contact_name="Vaibhav",
        )))

        uc = SendWhatsAppFollowUpUseCase(h.lead_repo, h.agent_repo, h.whatsapp_sender, h.analytics_repo)
        result = _run(uc.execute(SendWhatsAppFollowUpRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", lead_id=lead.id,
            template=WhatsAppTemplate.LEAD_FOLLOW_UP,
        ), acting_user=admin))

        self.assertTrue(result.success)
        self.assertEqual(len(h.whatsapp_sender.sent), 1)
        self.assertEqual(h.whatsapp_sender.sent[0].to_phone, "+919876543210")
        self.assertIn("Vaibhav", h.whatsapp_sender.sent[0].body)

    def test_lead_without_phone_rejected(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))
        admin = _make_admin(tenant.id, h)

        capture_uc = CaptureLeadUseCase(h.lead_repo, h.agent_repo, h.analytics_repo)
        lead = _run(capture_uc.execute(CaptureLeadRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", source=LeadSource.CHAT_WIDGET,
            contact_email="x@example.com",
        )))

        uc = SendWhatsAppFollowUpUseCase(h.lead_repo, h.agent_repo, h.whatsapp_sender, h.analytics_repo)
        with self.assertRaises(InvariantViolationError):
            _run(uc.execute(SendWhatsAppFollowUpRequestDTO(
                tenant_id=tenant.id.value, agent_slug="mestri-ai", lead_id=lead.id,
                template=WhatsAppTemplate.LEAD_FOLLOW_UP,
            ), acting_user=admin))


if __name__ == "__main__":
    unittest.main(verbosity=2)
