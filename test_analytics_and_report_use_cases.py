import asyncio, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.unit.harness import build_harness
from src.application.use_cases.analytics_ai.analytics_use_cases import (
    GetFullDashboardUseCase, GetRevenueForecastUseCase,
    AnalyticsDashboardRequestDTO, RevenueForecastRequestDTO,
    _compute_lead_funnel,
)
from src.domain.entities import Tenant, TenantStatus
from src.domain.entities.lead import Lead, LeadSource, LeadStatus
from src.domain.value_objects import BrandingConfig, ModelProvider, TenantId
from src.domain.value_objects.identifiers import AgentId
from agents.apna_mestri.analytics_ai.agent_config import build_analytics_agent


def _run(c): return asyncio.run(c)

def _make_tenant():
    t = Tenant.create("AM", "apna-mestri", BrandingConfig("AM", "#C0392B", "#F4D03F"))
    t.transition_to(TenantStatus.ACTIVE)
    return t

def _make_lead(tenant_id, status=LeadStatus.NEW, phone="9000000000"):
    l = Lead.create(
        tenant_id=tenant_id, agent_id=AgentId.generate(),
        source=LeadSource.WEBSITE_FORM, contact_name="Test", contact_phone=phone,
    )
    if status == LeadStatus.QUALIFIED:
        l.transition_to(LeadStatus.QUALIFYING)
        l.transition_to(LeadStatus.QUALIFIED)
    elif status == LeadStatus.CONVERTED:
        l.transition_to(LeadStatus.QUALIFYING)
        l.transition_to(LeadStatus.QUALIFIED)
        l.transition_to(LeadStatus.CONTACTED)
        l.transition_to(LeadStatus.CONVERTED)
    return l


class TestComputeLeadFunnel(unittest.TestCase):
    def test_empty_leads_returns_zero_funnel(self):
        funnel = _compute_lead_funnel([])
        self.assertEqual(funnel.total_leads, 0)
        self.assertEqual(funnel.conversion_rate, 0.0)

    def test_correct_counts_and_conversion_rate(self):
        h = build_harness()
        t = _make_tenant()
        leads = [
            _make_lead(t.id, LeadStatus.NEW, "9001"),
            _make_lead(t.id, LeadStatus.NEW, "9002"),
            _make_lead(t.id, LeadStatus.QUALIFIED, "9003"),
            _make_lead(t.id, LeadStatus.CONVERTED, "9004"),
        ]
        funnel = _compute_lead_funnel(leads)
        self.assertEqual(funnel.total_leads, 4)
        self.assertEqual(funnel.new, 2)
        self.assertEqual(funnel.converted, 1)
        self.assertAlmostEqual(funnel.conversion_rate, 25.0)


class TestGetFullDashboardUseCase(unittest.TestCase):
    def test_dashboard_returns_without_error(self):
        h = build_harness()
        t = _make_tenant()
        _run(h.tenant_repo.save(t))
        agent = build_analytics_agent(t.id)
        agent.activate()
        _run(h.agent_repo.save(agent))

        # Add some leads
        for i, status in enumerate([LeadStatus.NEW, LeadStatus.QUALIFIED, LeadStatus.CONVERTED]):
            lead = _make_lead(t.id, status, f"900000000{i}")
            _run(h.lead_repo.save(lead))

        h.llm_factory.scripted(ModelProvider.CLAUDE).queue_text_response(
            "Lead pipeline looks healthy with a 33% conversion rate. "
            "Worker availability is good across Hyderabad. "
            "Recommend increasing Google Ads spend to capture more high-value leads this month."
        )

        uc = GetFullDashboardUseCase(
            analytics_repo=h.analytics_repo,
            lead_repo=h.lead_repo,
            worker_repo=h.worker_repo,
            vendor_repo=h.vendor_repo,
            booking_repo=h.booking_repo,
            agent_repo=h.agent_repo,
            llm_factory=h.llm_factory,
        )
        result = _run(uc.execute(AnalyticsDashboardRequestDTO(tenant_id=t.id.value, days=30)))

        self.assertEqual(result.tenant_id, t.id.value)
        self.assertEqual(result.lead_funnel.total_leads, 3)
        self.assertIsNotNone(result.ai_narrative)
        self.assertGreater(len(result.ai_narrative), 0)

    def test_dashboard_works_with_no_data(self):
        """Zero-data state must not crash — common on fresh installs."""
        h = build_harness()
        t = _make_tenant()
        _run(h.tenant_repo.save(t))
        uc = GetFullDashboardUseCase(
            analytics_repo=h.analytics_repo, lead_repo=h.lead_repo,
            worker_repo=h.worker_repo, vendor_repo=h.vendor_repo,
            booking_repo=h.booking_repo, agent_repo=h.agent_repo,
            llm_factory=h.llm_factory,
        )
        result = _run(uc.execute(AnalyticsDashboardRequestDTO(tenant_id=t.id.value)))
        self.assertEqual(result.lead_funnel.total_leads, 0)
        self.assertEqual(result.workforce.total_workers, 0)
        self.assertEqual(result.vendors.total_vendors, 0)


class TestGetRevenueForecastUseCase(unittest.TestCase):
    def test_forecast_with_no_bookings_returns_zero(self):
        h = build_harness()
        t = _make_tenant()
        uc = GetRevenueForecastUseCase(h.booking_repo, None, h.llm_factory)
        result = _run(uc.execute(RevenueForecastRequestDTO(tenant_id=t.id.value)))
        self.assertEqual(result.current_active_bookings, 0)
        self.assertEqual(result.estimated_revenue_inr, 0.0)
        self.assertEqual(result.confidence, "low")

    def test_forecast_sums_active_booking_revenue(self):
        from src.application.use_cases.matching.matching_use_cases import (
            RegisterWorkerUseCase, CreateBookingUseCase, RegisterWorkerRequestDTO, CreateBookingRequestDTO,
        )
        h = build_harness()
        t = _make_tenant()
        _run(h.tenant_repo.save(t))

        reg_uc = RegisterWorkerUseCase(h.worker_repo)
        w = _run(reg_uc.execute(RegisterWorkerRequestDTO(
            tenant_id=t.id.value, full_name="Ram", phone="8888888888", category="mason",
            city="Hyderabad", locality="Gachibowli", experience_years=5,
            daily_rate_min=1000.0, daily_rate_max=1200.0,
        )))
        from src.domain.value_objects.identifiers import WorkerId
        worker = _run(h.worker_repo.get_by_id(WorkerId(w.id), t.id))
        worker.activate()
        _run(h.worker_repo.save(worker))

        book_uc = CreateBookingUseCase(h.booking_repo, h.worker_repo)
        _run(book_uc.execute(CreateBookingRequestDTO(
            tenant_id=t.id.value, worker_id=w.id, category="mason",
            customer_name="Customer", customer_phone="7777777777",
            project_description="Brickwork", location="Plot 5", city="Hyderabad",
            start_date="2025-09-01T08:00:00", estimated_days=10, agreed_daily_rate=1000.0,
        )))

        uc = GetRevenueForecastUseCase(h.booking_repo, None, h.llm_factory)
        result = _run(uc.execute(RevenueForecastRequestDTO(tenant_id=t.id.value)))
        # 10 days * ₹1000/day * 10% platform commission = ₹1000
        self.assertAlmostEqual(result.estimated_revenue_inr, 1000.0)
        self.assertEqual(result.current_active_bookings, 1)


class TestAnalyticsAgentConfig(unittest.TestCase):
    def test_builds_correctly(self):
        agent = build_analytics_agent(TenantId.generate())
        self.assertEqual(agent.slug, "apna-mestri-analytics")
        self.assertIn(
            __import__('src.domain.value_objects', fromlist=['KnowledgeDomain']).KnowledgeDomain.ANALYTICS_INSIGHTS,
            agent.system_prompt_config.knowledge_domains,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
