from __future__ import annotations
from fastapi import APIRouter, Depends, Query
from src.application.use_cases.analytics_ai.analytics_use_cases import (
    GetFullDashboardUseCase, GetRevenueForecastUseCase,
    AnalyticsDashboardRequestDTO, RevenueForecastRequestDTO,
)
from src.domain.entities import User
from src.infrastructure.persistence.in_memory.phase2_repositories import (
    InMemoryWorkerRepository, InMemoryVendorRepository, InMemoryServiceBookingRepository,
)
from src.presentation.api.v1.dependencies.container import get_llm_provider_factory
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.tenant_scope import require_tenant_scoped_user

router = APIRouter(prefix="/analytics-ai", tags=["Agent 6 — Analytics AI"])

# In production these are wired to the Postgres adapters
_worker_store = InMemoryWorkerRepository()
_vendor_store = InMemoryVendorRepository()
_booking_store = InMemoryServiceBookingRepository()


@router.get("/dashboard", summary="Full analytics dashboard with AI narrative")
async def get_dashboard(
    days: int = Query(default=30, ge=1, le=365),
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
):
    """
    Aggregates data from all agents into a single dashboard:
    lead funnel, workforce stats, vendor pipeline, booking volume,
    and an AI-generated narrative highlighting what needs attention.
    """
    uc = GetFullDashboardUseCase(
        analytics_repo=repos.analytics_repo,
        lead_repo=repos.lead_repo,
        worker_repo=_worker_store,
        vendor_repo=_vendor_store,
        booking_repo=_booking_store,
        agent_repo=repos.agent_repo,
        llm_factory=get_llm_provider_factory(),
    )
    return await uc.execute(AnalyticsDashboardRequestDTO(
        tenant_id=current_user.tenant_id.value, days=days,
    ))


@router.get("/revenue-forecast", summary="Revenue forecast based on active bookings")
async def get_revenue_forecast(
    forecast_days: int = Query(default=30, ge=7, le=90),
    current_user: User = Depends(require_tenant_scoped_user),
):
    """
    Estimates platform revenue from active bookings with confidence level
    and specific recommendations to improve forecast accuracy.
    """
    uc = GetRevenueForecastUseCase(_booking_store, None, get_llm_provider_factory())
    return await uc.execute(RevenueForecastRequestDTO(
        tenant_id=current_user.tenant_id.value, forecast_days=forecast_days,
    ))
