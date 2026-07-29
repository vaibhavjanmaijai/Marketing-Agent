"""
Agent 6 — Analytics AI for Apna Mestri.

Generates dashboards: lead conversion, marketing ROI, vendor growth,
customer growth, labour demand, city-wise trends, revenue forecasts.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from src.application.interfaces import LLMProviderFactory, LLMRequest, ChatTurn, ChatRole
from src.domain.entities.analytics import AnalyticsEventType
from src.domain.entities.lead import LeadStatus
from src.domain.repositories import (
    AgentRepository, AnalyticsRepository, LeadRepository,
)
from src.domain.repositories.phase2_repositories import (
    ServiceBookingRepository, VendorRepository, WorkerRepository,
)
from src.domain.value_objects import TenantId

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class AnalyticsDashboardRequestDTO:
    tenant_id: str
    days: int = 30
    agent_id: str | None = None


@dataclass(frozen=True, slots=True)
class LeadFunnelDTO:
    total_leads: int
    new: int
    qualifying: int
    qualified: int
    contacted: int
    converted: int
    disqualified: int
    conversion_rate: float


@dataclass(frozen=True, slots=True)
class WorkforceStatsDTO:
    total_workers: int
    active_workers: int
    available_workers: int
    total_bookings: int
    active_bookings: int
    completed_bookings: int
    top_category: str
    average_rating: float


@dataclass(frozen=True, slots=True)
class VendorStatsDTO:
    total_vendors: int
    active_vendors: int
    pending_review: int
    documents_pending: int


@dataclass(frozen=True, slots=True)
class FullDashboardDTO:
    tenant_id: str
    period_days: int
    generated_at: str
    lead_funnel: LeadFunnelDTO
    workforce: WorkforceStatsDTO
    vendors: VendorStatsDTO
    total_conversations: int
    total_messages: int
    total_escalations: int
    content_pieces_generated: int
    ai_narrative: str


@dataclass(frozen=True, slots=True)
class RevenueForecastRequestDTO:
    tenant_id: str
    agent_slug: str = "apna-mestri-analytics"
    forecast_days: int = 30


@dataclass(frozen=True, slots=True)
class RevenueForecastDTO:
    tenant_id: str
    forecast_period_days: int
    current_active_bookings: int
    estimated_revenue_inr: float
    confidence: str
    assumptions: list[str]
    recommendations: list[str]
    generated_at: str


_NARRATIVE_PROMPT = """You are the Analytics AI for Apna Mestri, a Hyderabad construction marketplace.

Generate a concise, actionable business narrative (3-4 sentences) based on these metrics:

Lead funnel:
- Total leads: {total_leads}
- Conversion rate: {conversion_rate:.1f}%
- Qualified: {qualified}
- Converted: {converted}

Workforce:
- Active workers: {active_workers}
- Available now: {available_workers}  
- Active bookings: {active_bookings}
- Avg rating: {avg_rating:.1f}/5

Vendors:
- Active vendors: {active_vendors}
- Pending review: {pending_review}

Period: Last {days} days

Focus on: what's going well, what needs attention, one specific recommendation.
Be specific about Hyderabad construction market context. Keep under 100 words."""


class GetFullDashboardUseCase:
    """
    Aggregates data from all Phase 2 repositories into a single
    dashboard view, then asks the Analytics AI to write a brief
    narrative interpretation of the numbers.
    """

    def __init__(
        self,
        analytics_repo: AnalyticsRepository,
        lead_repo: LeadRepository,
        worker_repo: WorkerRepository,
        vendor_repo: VendorRepository,
        booking_repo: ServiceBookingRepository,
        agent_repo: AgentRepository,
        llm_factory: LLMProviderFactory,
    ) -> None:
        self._analytics_repo = analytics_repo
        self._lead_repo = lead_repo
        self._worker_repo = worker_repo
        self._vendor_repo = vendor_repo
        self._booking_repo = booking_repo
        self._agent_repo = agent_repo
        self._llm_factory = llm_factory

    async def execute(self, req: AnalyticsDashboardRequestDTO) -> FullDashboardDTO:
        tenant_id = TenantId(req.tenant_id)

        # Lead funnel
        all_leads = await self._lead_repo.list_by_tenant(tenant_id, limit=10000)
        funnel = _compute_lead_funnel(all_leads)

        # Workforce
        all_workers = await self._worker_repo.list_by_tenant(tenant_id, limit=10000)
        from src.domain.entities.worker_profile import WorkerStatus, AvailabilityStatus
        from src.domain.entities.service_booking import BookingStatus
        active_workers = [w for w in all_workers if w.status == WorkerStatus.ACTIVE]
        available_workers = [w for w in active_workers if w.availability == AvailabilityStatus.AVAILABLE]

        from collections import Counter
        cat_counts = Counter(w.category.value for w in active_workers)
        top_category = cat_counts.most_common(1)[0][0] if cat_counts else "mason"
        avg_rating = (
            sum(w.rating for w in active_workers) / len(active_workers) if active_workers else 0.0
        )

        all_bookings = await self._booking_repo.list_by_tenant(tenant_id, limit=10000)
        active_bookings = [b for b in all_bookings if b.status in (
            BookingStatus.WORKER_ASSIGNED, BookingStatus.CONFIRMED, BookingStatus.IN_PROGRESS
        )]
        completed_bookings = [b for b in all_bookings if b.status == BookingStatus.COMPLETED]

        # Vendors
        from src.domain.entities.vendor_profile import VendorStatus as VS
        all_vendors = await self._vendor_repo.list_by_tenant(tenant_id, limit=10000)
        active_vendors = [v for v in all_vendors if v.status == VS.ACTIVE]
        pending_review = [v for v in all_vendors if v.status == VS.UNDER_REVIEW]
        docs_pending = [v for v in all_vendors if v.status == VS.DOCUMENTS_PENDING]

        # Core analytics — count events directly via existing interface
        try:
            from src.domain.entities.analytics import AnalyticsEventType as AET
            from datetime import datetime, timedelta, timezone
            since = datetime.now(timezone.utc) - timedelta(days=req.days)
            total_conversations = await self._analytics_repo.count_by_type(tenant_id, AET.CONVERSATION_STARTED, since)
            total_messages = await self._analytics_repo.count_by_type(tenant_id, AET.MESSAGE_SENT, since)
            total_escalations = await self._analytics_repo.count_by_type(tenant_id, AET.ESCALATION_TRIGGERED, since)
        except Exception:
            total_conversations = total_messages = total_escalations = 0

        # AI narrative
        ai_narrative = await self._generate_narrative(req, funnel, active_workers, available_workers, active_bookings, avg_rating, active_vendors, pending_review)

        return FullDashboardDTO(
            tenant_id=req.tenant_id,
            period_days=req.days,
            generated_at=datetime.now(timezone.utc).isoformat(),
            lead_funnel=funnel,
            workforce=WorkforceStatsDTO(
                total_workers=len(all_workers),
                active_workers=len(active_workers),
                available_workers=len(available_workers),
                total_bookings=len(all_bookings),
                active_bookings=len(active_bookings),
                completed_bookings=len(completed_bookings),
                top_category=top_category,
                average_rating=round(avg_rating, 2),
            ),
            vendors=VendorStatsDTO(
                total_vendors=len(all_vendors),
                active_vendors=len(active_vendors),
                pending_review=len(pending_review),
                documents_pending=len(docs_pending),
            ),
            total_conversations=total_conversations,
            total_messages=total_messages,
            total_escalations=total_escalations,
            content_pieces_generated=0,  # Wire to content_repo when Postgres adapter is ready
            ai_narrative=ai_narrative,
        )

    async def _generate_narrative(self, req, funnel, active_workers, available_workers, active_bookings, avg_rating, active_vendors, pending_review) -> str:
        try:
            agent = await self._agent_repo.get_by_slug("apna-mestri-analytics", TenantId(req.tenant_id))
            if not agent:
                return "Analytics summary ready. Enable the Analytics AI agent for AI-generated insights."

            provider = self._llm_factory.get_provider(agent.model_config_.provider)
            prompt = _NARRATIVE_PROMPT.format(
                total_leads=funnel.total_leads,
                conversion_rate=funnel.conversion_rate,
                qualified=funnel.qualified,
                converted=funnel.converted,
                active_workers=len(active_workers),
                available_workers=len(available_workers),
                active_bookings=len(active_bookings),
                avg_rating=avg_rating,
                active_vendors=len(active_vendors),
                pending_review=len(pending_review),
                days=req.days,
            )
            result = await provider.complete(LLMRequest(
                system_prompt="You are a concise business analyst. Write in plain English, no bullet points.",
                messages=(ChatTurn(role=ChatRole.USER, content=prompt),),
                model_name=agent.model_config_.model_name,
                temperature=0.4,
                max_output_tokens=200,
            ))
            return result.content
        except Exception as exc:
            logger.warning("Analytics narrative generation failed: %s", exc)
            return f"Dashboard covers {req.days} days. AI narrative unavailable."


class GetRevenueForecastUseCase:
    """
    Forecasts revenue based on active bookings, average job duration,
    and day rates. Provides confidence level and recommendations.
    """

    def __init__(
        self,
        booking_repo: ServiceBookingRepository,
        agent_repo: AgentRepository,
        llm_factory: LLMProviderFactory,
    ) -> None:
        self._booking_repo = booking_repo
        self._agent_repo = agent_repo
        self._llm_factory = llm_factory

    async def execute(self, req: RevenueForecastRequestDTO) -> RevenueForecastDTO:
        tenant_id = TenantId(req.tenant_id)
        from src.domain.entities.service_booking import BookingStatus

        active_bookings = await self._booking_repo.list_by_tenant(
            tenant_id, limit=1000
        )
        active = [b for b in active_bookings if b.status in (
            BookingStatus.WORKER_ASSIGNED, BookingStatus.CONFIRMED, BookingStatus.IN_PROGRESS
        )]

        # Naive forecast: sum remaining estimated revenue from active bookings
        estimated_revenue = sum(b.estimated_total for b in active)

        # Platform commission at 10%
        platform_revenue = estimated_revenue * 0.10

        confidence = "high" if len(active) >= 10 else "medium" if len(active) >= 3 else "low"

        assumptions = [
            f"Based on {len(active)} active bookings",
            "Platform commission rate: 10%",
            "Assumes all active bookings complete as scheduled",
            "Excludes new bookings expected in the forecast period",
        ]
        recommendations = []
        if len(active) < 5:
            recommendations.append("Low booking volume — increase marketing spend on lead generation")
        if platform_revenue > 50000:
            recommendations.append("Strong revenue month — consider expanding to new localities")

        return RevenueForecastDTO(
            tenant_id=req.tenant_id,
            forecast_period_days=req.forecast_days,
            current_active_bookings=len(active),
            estimated_revenue_inr=round(platform_revenue, 2),
            confidence=confidence,
            assumptions=assumptions,
            recommendations=recommendations,
            generated_at=datetime.now(timezone.utc).isoformat(),
        )


def _compute_lead_funnel(leads) -> LeadFunnelDTO:
    counts = {s.value: 0 for s in LeadStatus}
    for lead in leads:
        counts[lead.status.value] = counts.get(lead.status.value, 0) + 1

    total = len(leads)
    converted = counts.get("converted", 0)
    conv_rate = round((converted / total * 100), 1) if total > 0 else 0.0

    return LeadFunnelDTO(
        total_leads=total,
        new=counts.get("new", 0),
        qualifying=counts.get("qualifying", 0),
        qualified=counts.get("qualified", 0),
        contacted=counts.get("contacted", 0),
        converted=converted,
        disqualified=counts.get("disqualified", 0),
        conversion_rate=conv_rate,
    )
