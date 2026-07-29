"""
Agent 4 — Labour & Contractor Matching AI use cases.

Intelligently recommends the nearest labour, best-rated contractors,
architects, electricians, plumbers — based on location, skill,
availability, ratings, previous work, and pricing.
"""
from __future__ import annotations

import math
import logging
from dataclasses import dataclass, field

from src.domain.entities.service_booking import ServiceBooking, BookingStatus
from src.domain.entities.worker_profile import WorkerProfile, WorkerStatus, AvailabilityStatus
from src.domain.exceptions import EntityNotFoundError, InvariantViolationError
from src.domain.repositories.phase2_repositories import WorkerRepository, ServiceBookingRepository
from src.domain.value_objects import TenantId, WorkerCategory
from src.domain.value_objects.identifiers import WorkerId

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RegisterWorkerRequestDTO:
    tenant_id: str
    full_name: str
    phone: str
    category: str          # WorkerCategory value
    city: str
    locality: str
    experience_years: int
    daily_rate_min: float
    daily_rate_max: float
    skills: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    has_own_tools: bool = False
    is_team_leader: bool = False
    team_size: int = 1
    latitude: float | None = None
    longitude: float | None = None


@dataclass(frozen=True, slots=True)
class WorkerDTO:
    id: str
    full_name: str
    category: str
    city: str
    locality: str
    status: str
    availability: str
    experience_years: int
    daily_rate_min: float
    daily_rate_max: float
    rating: float
    total_jobs_completed: int
    skills: list[str]
    verified: bool
    has_own_tools: bool
    team_size: int
    distance_km: float | None = None
    match_score: float | None = None
    match_reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class MatchWorkersRequestDTO:
    tenant_id: str
    category: str           # WorkerCategory value
    city: str
    locality: str = ""
    latitude: float | None = None
    longitude: float | None = None
    max_daily_rate: float | None = None
    min_rating: float = 0.0
    min_experience_years: int = 0
    requires_own_tools: bool = False
    min_team_size: int = 1
    limit: int = 5


@dataclass(frozen=True, slots=True)
class MatchResultDTO:
    query_category: str
    query_city: str
    total_found: int
    workers: list[WorkerDTO]
    recommendation_notes: str


@dataclass(frozen=True, slots=True)
class CreateBookingRequestDTO:
    tenant_id: str
    worker_id: str
    category: str
    customer_name: str
    customer_phone: str
    project_description: str
    location: str
    city: str
    start_date: str           # ISO format
    estimated_days: int
    agreed_daily_rate: float
    lead_id: str | None = None


@dataclass(frozen=True, slots=True)
class BookingDTO:
    id: str
    worker_id: str | None
    category: str
    customer_name: str
    customer_phone: str
    project_description: str
    location: str
    city: str
    status: str
    estimated_days: int
    agreed_daily_rate: float
    estimated_total: float
    ai_match_score: float
    created_at: str


def _compute_match_score(
    worker: WorkerProfile,
    req: MatchWorkersRequestDTO,
) -> tuple[float, list[str]]:
    """
    Scores a worker 0–100 based on: rating (40%), distance (30%),
    price fit (20%), experience (10%).
    """
    score = 0.0
    reasons = []

    # Rating score (0-40)
    rating_score = (worker.rating / 5.0) * 40
    score += rating_score
    if worker.rating >= 4.5:
        reasons.append(f"Highly rated ({worker.rating}/5)")
    elif worker.rating >= 4.0:
        reasons.append(f"Well rated ({worker.rating}/5)")

    # Distance score (0-30)
    if req.latitude and req.longitude and worker.latitude and worker.longitude:
        dist = worker.distance_km(req.latitude, req.longitude) or 50.0
        dist_score = max(0, 30 - (dist * 3))
        score += dist_score
        if dist <= 5:
            reasons.append(f"Very close ({dist:.1f} km away)")
        elif dist <= 15:
            reasons.append(f"Nearby ({dist:.1f} km away)")
    elif worker.locality and req.locality and worker.locality.lower() == req.locality.lower():
        score += 25
        reasons.append(f"Works in {req.locality}")
    else:
        score += 10  # Same city
        reasons.append(f"Available in {req.city}")

    # Price fit (0-20)
    if req.max_daily_rate:
        if worker.daily_rate_min <= req.max_daily_rate:
            price_headroom = (req.max_daily_rate - worker.daily_rate_min) / req.max_daily_rate
            price_score = min(20, price_headroom * 30)
            score += price_score
            if worker.daily_rate_min <= req.max_daily_rate * 0.8:
                reasons.append(f"Competitive rate (₹{worker.daily_rate_min:.0f}/day)")
    else:
        score += 10  # No budget constraint, neutral

    # Experience (0-10)
    exp_score = min(10, worker.experience_years * 1.5)
    score += exp_score
    if worker.experience_years >= 5:
        reasons.append(f"{worker.experience_years} years experience")

    # Bonus: verified
    if worker.verified:
        score += 5
        reasons.append("Identity verified ✓")

    # Bonus: own tools
    if req.requires_own_tools and worker.has_own_tools:
        score += 3
        reasons.append("Has own tools")

    return round(min(score, 100.0), 1), reasons


class RegisterWorkerUseCase:
    def __init__(self, worker_repo: WorkerRepository) -> None:
        self._worker_repo = worker_repo

    async def execute(self, req: RegisterWorkerRequestDTO) -> WorkerDTO:
        tenant_id = TenantId(req.tenant_id)
        try:
            category = WorkerCategory(req.category)
        except ValueError:
            raise InvariantViolationError(f"Unknown worker category: {req.category!r}")

        existing = await self._worker_repo.find_by_phone(req.phone, tenant_id)
        if existing:
            from src.domain.exceptions import EntityAlreadyExistsError
            raise EntityAlreadyExistsError("WorkerProfile", f"phone={req.phone}")

        worker = WorkerProfile.create(
            tenant_id=tenant_id, full_name=req.full_name, phone=req.phone,
            category=category, city=req.city, locality=req.locality,
            experience_years=req.experience_years,
            daily_rate_min=req.daily_rate_min, daily_rate_max=req.daily_rate_max,
        )
        worker.skills = req.skills
        if req.languages:
            worker.languages = req.languages
        worker.has_own_tools = req.has_own_tools
        worker.is_team_leader = req.is_team_leader
        worker.team_size = req.team_size
        if req.latitude:
            worker.latitude = req.latitude
        if req.longitude:
            worker.longitude = req.longitude

        await self._worker_repo.save(worker)
        return _worker_to_dto(worker)


class MatchWorkersUseCase:
    """
    The core matching engine: finds available workers for a request,
    scores each one using the multi-factor algorithm, and returns an
    ordered shortlist with match reasons the customer can understand.
    """

    def __init__(self, worker_repo: WorkerRepository) -> None:
        self._worker_repo = worker_repo

    async def execute(self, req: MatchWorkersRequestDTO) -> MatchResultDTO:
        tenant_id = TenantId(req.tenant_id)
        try:
            category = WorkerCategory(req.category)
        except ValueError:
            raise InvariantViolationError(f"Unknown category: {req.category!r}")

        candidates = await self._worker_repo.find_available(
            tenant_id, category=category, city=req.city,
            min_rating=req.min_rating,
            max_daily_rate=req.max_daily_rate,
            limit=50,  # Score more than needed, then cut to limit
        )

        # Apply additional filters not in the repository query
        candidates = [
            w for w in candidates
            if w.experience_years >= req.min_experience_years
            and w.team_size >= req.min_team_size
            and (not req.requires_own_tools or w.has_own_tools)
        ]

        # Score and sort
        scored: list[tuple[float, list[str], WorkerProfile]] = []
        for w in candidates:
            score, reasons = _compute_match_score(w, req)
            scored.append((score, reasons, w))
        scored.sort(key=lambda x: x[0], reverse=True)

        top = scored[:req.limit]
        worker_dtos = [
            _worker_to_dto(w, match_score=s, match_reasons=r, req=req)
            for s, r, w in top
        ]

        notes = _generate_recommendation_notes(req, worker_dtos)
        return MatchResultDTO(
            query_category=req.category,
            query_city=req.city,
            total_found=len(candidates),
            workers=worker_dtos,
            recommendation_notes=notes,
        )


class CreateBookingUseCase:
    def __init__(self, booking_repo: ServiceBookingRepository, worker_repo: WorkerRepository) -> None:
        self._booking_repo = booking_repo
        self._worker_repo = worker_repo

    async def execute(self, req: CreateBookingRequestDTO) -> BookingDTO:
        from datetime import datetime
        tenant_id = TenantId(req.tenant_id)
        worker_id = WorkerId(req.worker_id)

        worker = await self._worker_repo.get_by_id(worker_id, tenant_id)
        if worker is None:
            raise EntityNotFoundError("WorkerProfile", req.worker_id)
        if not worker.is_available:
            raise InvariantViolationError(f"Worker {req.worker_id} is not available.")

        try:
            category = WorkerCategory(req.category)
        except ValueError:
            raise InvariantViolationError(f"Unknown category: {req.category!r}")

        from src.domain.value_objects.identifiers import LeadId
        lead_id = LeadId(req.lead_id) if req.lead_id else None

        start_date = datetime.fromisoformat(req.start_date)
        booking = ServiceBooking.create(
            tenant_id=tenant_id, category=category,
            customer_name=req.customer_name, customer_phone=req.customer_phone,
            project_description=req.project_description, location=req.location,
            city=req.city, start_date=start_date,
            estimated_days=req.estimated_days, agreed_daily_rate=req.agreed_daily_rate,
            lead_id=lead_id,
        )
        booking.assign_worker(worker_id, match_score=0.0, reasons=["Manually selected"])

        worker.update_availability(AvailabilityStatus.BUSY)
        await self._worker_repo.save(worker)
        await self._booking_repo.save(booking)
        return _booking_to_dto(booking)


class UpdateWorkerAvailabilityUseCase:
    def __init__(self, worker_repo: WorkerRepository) -> None:
        self._worker_repo = worker_repo

    async def execute(self, tenant_id_str: str, worker_id_str: str, availability: str) -> WorkerDTO:
        tenant_id = TenantId(tenant_id_str)
        worker = await self._worker_repo.get_by_id(WorkerId(worker_id_str), tenant_id)
        if worker is None:
            raise EntityNotFoundError("WorkerProfile", worker_id_str)
        try:
            avail = AvailabilityStatus(availability)
        except ValueError:
            raise InvariantViolationError(f"Unknown availability status: {availability!r}")
        worker.update_availability(avail)
        await self._worker_repo.save(worker)
        return _worker_to_dto(worker)


def _generate_recommendation_notes(req: MatchWorkersRequestDTO, workers: list[WorkerDTO]) -> str:
    if not workers:
        return (f"No {req.category.replace('_', ' ')}s available in {req.city} "
                "matching your criteria. Try relaxing filters or check back later.")
    top = workers[0]
    notes = f"Found {len(workers)} {req.category.replace('_', ' ')}(s) in {req.city}. "
    notes += f"Top recommendation: {top.full_name}"
    if top.distance_km:
        notes += f" ({top.distance_km:.1f} km away)"
    notes += f", rated {top.rating}/5, from ₹{top.daily_rate_min:.0f}/day."
    return notes


def _worker_to_dto(
    w: WorkerProfile,
    match_score: float | None = None,
    match_reasons: list[str] | None = None,
    req: MatchWorkersRequestDTO | None = None,
) -> WorkerDTO:
    dist = None
    if req and req.latitude and req.longitude:
        dist = w.distance_km(req.latitude, req.longitude)
    return WorkerDTO(
        id=w.id.value, full_name=w.full_name, category=w.category.value,
        city=w.city, locality=w.locality, status=w.status.value,
        availability=w.availability.value, experience_years=w.experience_years,
        daily_rate_min=w.daily_rate_min, daily_rate_max=w.daily_rate_max,
        rating=w.rating, total_jobs_completed=w.total_jobs_completed,
        skills=w.skills, verified=w.verified, has_own_tools=w.has_own_tools,
        team_size=w.team_size, distance_km=dist,
        match_score=match_score, match_reasons=match_reasons or [],
    )


def _booking_to_dto(b: ServiceBooking) -> BookingDTO:
    return BookingDTO(
        id=b.id.value, worker_id=b.worker_id.value if b.worker_id else None,
        category=b.category.value, customer_name=b.customer_name,
        customer_phone=b.customer_phone, project_description=b.project_description,
        location=b.location, city=b.city, status=b.status.value,
        estimated_days=b.estimated_days, agreed_daily_rate=b.agreed_daily_rate,
        estimated_total=b.estimated_total, ai_match_score=b.ai_match_score,
        created_at=b.created_at.isoformat(),
    )
