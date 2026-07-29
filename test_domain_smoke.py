import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.unit.harness import build_harness

from src.application.dto.analytics_dto import DashboardSummaryRequestDTO, TimeSeriesRequestDTO
from src.application.dto.lead_dto import CaptureLeadRequestDTO
from src.application.dto.lead_dto import UpdateLeadStatusRequestDTO
from src.application.dto.report_dto import GenerateReportRequestDTO, ReportPeriod
from src.application.use_cases.analytics.analytics_use_cases import (
    GetDashboardSummaryUseCase,
    GetTimeSeriesUseCase,
)
from src.application.use_cases.lead.lead_use_cases import CaptureLeadUseCase, UpdateLeadStatusUseCase
from src.application.use_cases.report.report_use_cases import GenerateReportUseCase
from src.domain.entities import (
    Agent,
    AnalyticsEvent,
    AnalyticsEventType,
    LeadSource,
    LeadStatus,
    ModelConfig,
    SystemPromptConfig,
    Tenant,
    TenantStatus,
    User,
)
from src.domain.exceptions import TenantIsolationViolationError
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
        AgentPersonality(name="Mestri AI", tones=(AgentTone.PROFESSIONAL,), persona_description="Helper"),
        SystemPromptConfig(base_instructions="Help.", knowledge_domains=(KnowledgeDomain.CONSTRUCTION,)),
        ModelConfig(provider=ModelProvider.CLAUDE, model_name="claude-sonnet-4-6"),
    )
    agent.activate()
    return agent


def _make_viewer(tenant_id, h):
    hashed = h.password_hasher.hash("Pass123!")
    return User.create(Email("viewer@apnamestri.com"), "Viewer", UserRole.TENANT_VIEWER, hashed, tenant_id)


class TestDashboardSummaryUseCase(unittest.TestCase):
    def test_summary_aggregates_correctly(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))
        viewer = _make_viewer(tenant.id, h)

        # seed some analytics events directly
        for _ in range(5):
            _run(h.analytics_repo.record(AnalyticsEvent.create(tenant.id, AnalyticsEventType.MESSAGE_SENT, agent.id)))
        for _ in range(2):
            _run(h.analytics_repo.record(AnalyticsEvent.create(tenant.id, AnalyticsEventType.LEAD_CAPTURED, agent.id)))
        _run(h.analytics_repo.record(AnalyticsEvent.create(tenant.id, AnalyticsEventType.LEAD_QUALIFIED, agent.id)))
        _run(h.analytics_repo.record(AnalyticsEvent.create(tenant.id, AnalyticsEventType.ESCALATION_TRIGGERED, agent.id)))
        _run(h.analytics_repo.record(AnalyticsEvent.create(tenant.id, AnalyticsEventType.KNOWLEDGE_QUERY_MISS, agent.id)))

        uc = GetDashboardSummaryUseCase(h.analytics_repo, h.conversation_repo)
        summary = _run(uc.execute(DashboardSummaryRequestDTO(tenant_id=tenant.id.value), acting_user=viewer))

        self.assertEqual(summary.total_messages, 5)
        self.assertEqual(summary.total_leads_captured, 2)
        self.assertEqual(summary.total_leads_qualified, 1)
        self.assertEqual(summary.total_escalations, 1)
        self.assertAlmostEqual(summary.knowledge_query_miss_rate, 1 / 5)

    def test_zero_traffic_does_not_divide_by_zero(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        viewer = _make_viewer(tenant.id, h)

        uc = GetDashboardSummaryUseCase(h.analytics_repo, h.conversation_repo)
        summary = _run(uc.execute(DashboardSummaryRequestDTO(tenant_id=tenant.id.value), acting_user=viewer))
        self.assertEqual(summary.total_messages, 0)
        self.assertEqual(summary.knowledge_query_miss_rate, 0.0)
        self.assertEqual(summary.fallback_model_usage_rate, 0.0)

    def test_cross_tenant_analytics_blocked(self):
        h = build_harness()
        tenant_a = _make_active_tenant()
        _run(h.tenant_repo.save(tenant_a))
        tenant_b = Tenant.create("Other", "other", BrandingConfig("Other", "#000000", "#ffffff"))
        tenant_b.transition_to(TenantStatus.ACTIVE)
        _run(h.tenant_repo.save(tenant_b))
        viewer_b = _make_viewer(tenant_b.id, h)

        uc = GetDashboardSummaryUseCase(h.analytics_repo, h.conversation_repo)
        with self.assertRaises(TenantIsolationViolationError):
            _run(uc.execute(DashboardSummaryRequestDTO(tenant_id=tenant_a.id.value), acting_user=viewer_b))


class TestTimeSeriesUseCase(unittest.TestCase):
    def test_time_series_buckets_by_day(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))
        viewer = _make_viewer(tenant.id, h)

        for _ in range(3):
            _run(h.analytics_repo.record(AnalyticsEvent.create(tenant.id, AnalyticsEventType.MESSAGE_SENT, agent.id)))

        uc = GetTimeSeriesUseCase(h.analytics_repo)
        series = _run(uc.execute(
            TimeSeriesRequestDTO(tenant_id=tenant.id.value, event_type=AnalyticsEventType.MESSAGE_SENT),
            acting_user=viewer,
        ))
        self.assertEqual(len(series), 1)  # all events recorded "now" -> 1 bucket
        self.assertEqual(series[0].count, 3)


class TestGenerateReportUseCase(unittest.TestCase):
    def test_report_includes_summary_and_qualified_leads(self):
        h = build_harness()
        tenant = _make_active_tenant()
        _run(h.tenant_repo.save(tenant))
        agent = _make_active_agent(tenant.id)
        _run(h.agent_repo.save(agent))
        viewer = _make_viewer(tenant.id, h)
        hashed = h.password_hasher.hash("Pass1!")
        admin = User.create(Email("admin@apnamestri.com"), "Admin", UserRole.TENANT_ADMIN, hashed, tenant.id)

        capture_uc = CaptureLeadUseCase(h.lead_repo, h.agent_repo, h.analytics_repo)
        lead = _run(capture_uc.execute(CaptureLeadRequestDTO(
            tenant_id=tenant.id.value, agent_slug="mestri-ai", source=LeadSource.CHAT_WIDGET,
            contact_phone="+919876543210", contact_name="Vaibhav",
        )))
        update_uc = UpdateLeadStatusUseCase(h.lead_repo, h.analytics_repo)
        _run(update_uc.execute(
            UpdateLeadStatusRequestDTO(
                tenant_id=tenant.id.value, lead_id=lead.id, new_status=LeadStatus.QUALIFYING
            ), acting_user=admin,
        ))
        _run(update_uc.execute(
            UpdateLeadStatusRequestDTO(
                tenant_id=tenant.id.value, lead_id=lead.id, new_status=LeadStatus.QUALIFIED
            ), acting_user=admin,
        ))

        dashboard_uc = GetDashboardSummaryUseCase(h.analytics_repo, h.conversation_repo)
        report_uc = GenerateReportUseCase(dashboard_uc, h.lead_repo)
        report = _run(report_uc.execute(
            GenerateReportRequestDTO(tenant_id=tenant.id.value, agent_id=None, period=ReportPeriod.WEEKLY),
            acting_user=viewer,
        ))
        self.assertEqual(len(report.top_leads), 1)
        self.assertEqual(report.top_leads[0]["contact_name"], "Vaibhav")
        self.assertIn("conversations", report.narrative)


if __name__ == "__main__":
    unittest.main(verbosity=2)
