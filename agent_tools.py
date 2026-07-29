from __future__ import annotations

from src.application.dto.analytics_dto import DashboardSummaryRequestDTO
from src.application.dto.report_dto import GenerateReportRequestDTO, ReportDTO, ReportPeriod
from src.application.use_cases.analytics.analytics_use_cases import GetDashboardSummaryUseCase
from src.domain.entities import LeadStatus, User
from src.domain.exceptions import TenantIsolationViolationError
from src.domain.repositories import LeadRepository
from src.domain.value_objects import AgentId, TenantId

_PERIOD_DAYS = {
    ReportPeriod.DAILY: 1,
    ReportPeriod.WEEKLY: 7,
    ReportPeriod.MONTHLY: 30,
}


class GenerateReportUseCase:
    """
    Backs POST /report: produces a structured digest combining the
    dashboard summary with a top-leads snapshot, plus a short plain-
    language narrative. This is what a scheduled job would feed into
    EmailSenderPort for a "your weekly Apna Mestri report" email, and what
    the admin dashboard's "Reports" view renders directly.

    Deliberately composes GetDashboardSummaryUseCase rather than
    duplicating its aggregation logic - reports and the live dashboard
    must never silently drift apart in what they count as a "lead" or a
    "conversation".
    """

    def __init__(
        self,
        dashboard_summary_use_case: GetDashboardSummaryUseCase,
        lead_repo: LeadRepository,
    ) -> None:
        self._dashboard = dashboard_summary_use_case
        self._leads = lead_repo

    async def execute(self, request: GenerateReportRequestDTO, acting_user: User) -> ReportDTO:
        acting_user.require("analytics.view", "report")
        tenant_id = TenantId(request.tenant_id)
        if not acting_user.belongs_to_tenant(tenant_id):
            raise TenantIsolationViolationError(str(acting_user.tenant_id), request.tenant_id, "report")

        days = _PERIOD_DAYS[request.period]
        summary = await self._dashboard.execute(
            DashboardSummaryRequestDTO(tenant_id=request.tenant_id, agent_id=request.agent_id, days=days),
            acting_user=acting_user,
        )

        agent_id = AgentId(request.agent_id) if request.agent_id else None
        qualified_leads = await self._leads.list_by_tenant(
            tenant_id, agent_id=agent_id, status=LeadStatus.QUALIFIED, limit=10
        )
        top_leads = [
            {
                "id": lead.id.value,
                "contact_name": lead.contact_name,
                "contact_phone": lead.contact_phone,
                "contact_email": lead.contact_email,
                "tags": lead.tags,
            }
            for lead in qualified_leads
        ]

        narrative = self._build_narrative(request.period, summary)

        from datetime import datetime, timezone

        return ReportDTO(
            tenant_id=request.tenant_id,
            period=request.period,
            generated_at=datetime.now(timezone.utc).isoformat(),
            summary={
                "total_conversations": summary.total_conversations,
                "total_messages": summary.total_messages,
                "total_leads_captured": summary.total_leads_captured,
                "total_leads_qualified": summary.total_leads_qualified,
                "total_escalations": summary.total_escalations,
                "knowledge_query_miss_rate": summary.knowledge_query_miss_rate,
                "fallback_model_usage_rate": summary.fallback_model_usage_rate,
            },
            top_leads=top_leads,
            narrative=narrative,
        )

    @staticmethod
    def _build_narrative(period: ReportPeriod, summary) -> str:
        period_label = {"daily": "today", "weekly": "this week", "monthly": "this month"}[period.value]
        lines = [
            f"Over the {period_label.replace('this ', 'last ') if period_label != 'today' else period_label}, "
            f"your agent handled {summary.total_conversations} conversations "
            f"and {summary.total_messages} messages.",
            f"{summary.total_leads_captured} leads were captured, "
            f"{summary.total_leads_qualified} of which were qualified.",
        ]
        if summary.total_escalations > 0:
            lines.append(f"{summary.total_escalations} conversations were escalated to a human agent.")
        if summary.knowledge_query_miss_rate > 0.2:
            lines.append(
                "Note: a notable share of questions found no matching knowledge base "
                "content - consider adding more documents to reduce gaps."
            )
        return " ".join(lines)
