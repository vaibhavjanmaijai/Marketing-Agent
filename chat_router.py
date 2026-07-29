from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.application.dto.analytics_dto import DashboardSummaryRequestDTO, TimeSeriesRequestDTO
from src.application.dto.report_dto import GenerateReportRequestDTO, ReportPeriod
from src.application.use_cases.analytics.analytics_use_cases import (
    GetDashboardSummaryUseCase,
    GetTimeSeriesUseCase,
)
from src.application.use_cases.report.report_use_cases import GenerateReportUseCase
from src.domain.entities import AnalyticsEventType, User
from src.presentation.api.schemas import (
    DashboardSummaryResponseSchema,
    ReportResponseSchema,
    TimeSeriesPointSchema,
)
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.tenant_scope import require_tenant_scoped_user

router = APIRouter(tags=["Analytics & Reports"])


@router.get("/analytics/summary", response_model=DashboardSummaryResponseSchema, summary="Dashboard summary metrics")
async def get_dashboard_summary(
    agent_id: str | None = Query(default=None),
    days: int = Query(default=30, ge=1, le=365),
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> DashboardSummaryResponseSchema:
    use_case = GetDashboardSummaryUseCase(repos.analytics_repo, repos.conversation_repo)
    result = await use_case.execute(
        DashboardSummaryRequestDTO(tenant_id=current_user.tenant_id.value, agent_id=agent_id, days=days),
        acting_user=current_user,
    )
    return DashboardSummaryResponseSchema(**result.__dict__)


@router.get("/analytics/timeseries", response_model=list[TimeSeriesPointSchema], summary="Daily time series for one event type")
async def get_time_series(
    event_type: AnalyticsEventType = Query(...),
    days: int = Query(default=30, ge=1, le=365),
    agent_id: str | None = Query(default=None),
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> list[TimeSeriesPointSchema]:
    use_case = GetTimeSeriesUseCase(repos.analytics_repo)
    results = await use_case.execute(
        TimeSeriesRequestDTO(tenant_id=current_user.tenant_id.value, event_type=event_type, days=days, agent_id=agent_id),
        acting_user=current_user,
    )
    return [TimeSeriesPointSchema(date=r.date, count=r.count) for r in results]


@router.post("/report", response_model=ReportResponseSchema, summary="Generate a periodic digest report")
async def generate_report(
    agent_id: str | None = Query(default=None),
    period: ReportPeriod = Query(default=ReportPeriod.WEEKLY),
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> ReportResponseSchema:
    dashboard_uc = GetDashboardSummaryUseCase(repos.analytics_repo, repos.conversation_repo)
    use_case = GenerateReportUseCase(dashboard_uc, repos.lead_repo)
    result = await use_case.execute(
        GenerateReportRequestDTO(tenant_id=current_user.tenant_id.value, agent_id=agent_id, period=period),
        acting_user=current_user,
    )
    return ReportResponseSchema(**result.__dict__)
