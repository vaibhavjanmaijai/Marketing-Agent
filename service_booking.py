from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from src.domain.exceptions import InvariantViolationError
from src.domain.value_objects import TenantId, WorkerCategory
from src.domain.value_objects.identifiers import WorkerId


class WorkerStatus(str, Enum):
    PENDING_VERIFICATION = "pending_verification"
    ACTIVE = "active"
    INACTIVE = "inactive"
    SUSPENDED = "suspended"
    BLACKLISTED = "blacklisted"


class AvailabilityStatus(str, Enum):
    AVAILABLE = "available"
    BUSY = "busy"
    ON_LEAVE = "on_leave"
    UNAVAILABLE = "unavailable"


@dataclass(slots=True)
class WorkerProfile:
    """
    Represents a labour, mestri, contractor, electrician, plumber,
    carpenter, painter, fabricator, architect, or civil engineer
    registered on Apna Mestri. Used by the Labour Matching AI to
    intelligently recommend the best match for a customer's project
    based on location, skill, availability, ratings, and pricing.
    """

    id: WorkerId
    tenant_id: TenantId
    full_name: str
    phone: str
    category: WorkerCategory
    sub_categories: list[str]          # e.g. ["tiling", "marble", "granite"]
    status: WorkerStatus
    availability: AvailabilityStatus
    city: str
    locality: str                      # neighbourhood/area within city
    latitude: float | None
    longitude: float | None
    experience_years: int
    daily_rate_min: float              # INR
    daily_rate_max: float
    rating: float                      # 0.0 – 5.0
    total_jobs_completed: int
    skills: list[str]
    languages: list[str]
    has_own_tools: bool
    is_team_leader: bool
    team_size: int                     # 1 = individual
    verified: bool
    identity_verified: bool
    documents: list[str]               # document IDs
    profile_photo_url: str | None
    portfolio_urls: list[str]
    bio: str
    qualification_data: dict
    metadata: dict
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        if not self.full_name.strip():
            raise InvariantViolationError("WorkerProfile.full_name cannot be empty.")
        if not self.phone.strip():
            raise InvariantViolationError("WorkerProfile.phone cannot be empty.")
        if not self.city.strip():
            raise InvariantViolationError("WorkerProfile.city cannot be empty.")
        if self.daily_rate_min < 0 or self.daily_rate_max < 0:
            raise InvariantViolationError("Day rates cannot be negative.")
        if self.daily_rate_max < self.daily_rate_min:
            raise InvariantViolationError("daily_rate_max must be >= daily_rate_min.")
        if not (0.0 <= self.rating <= 5.0):
            raise InvariantViolationError("Rating must be between 0.0 and 5.0.")
        if self.team_size < 1:
            raise InvariantViolationError("team_size must be at least 1.")

    @staticmethod
    def create(
        tenant_id: TenantId,
        full_name: str,
        phone: str,
        category: WorkerCategory,
        city: str,
        locality: str,
        experience_years: int,
        daily_rate_min: float,
        daily_rate_max: float,
    ) -> "WorkerProfile":
        now = datetime.now(timezone.utc)
        return WorkerProfile(
            id=WorkerId.generate(),
            tenant_id=tenant_id,
            full_name=full_name,
            phone=phone,
            category=category,
            sub_categories=[],
            status=WorkerStatus.PENDING_VERIFICATION,
            availability=AvailabilityStatus.AVAILABLE,
            city=city,
            locality=locality,
            latitude=None,
            longitude=None,
            experience_years=experience_years,
            daily_rate_min=daily_rate_min,
            daily_rate_max=daily_rate_max,
            rating=0.0,
            total_jobs_completed=0,
            skills=[],
            languages=["Telugu", "Hindi"],
            has_own_tools=False,
            is_team_leader=False,
            team_size=1,
            verified=False,
            identity_verified=False,
            documents=[],
            profile_photo_url=None,
            portfolio_urls=[],
            bio="",
            qualification_data={},
            metadata={},
            created_at=now,
            updated_at=now,
        )

    def activate(self) -> None:
        self.status = WorkerStatus.ACTIVE
        self.updated_at = datetime.now(timezone.utc)

    def mark_verified(self) -> None:
        self.verified = True
        self.identity_verified = True
        self.updated_at = datetime.now(timezone.utc)

    def update_availability(self, status: AvailabilityStatus) -> None:
        self.availability = status
        self.updated_at = datetime.now(timezone.utc)

    def update_rating(self, new_rating: float, completed_job: bool = True) -> None:
        if not (0.0 <= new_rating <= 5.0):
            raise InvariantViolationError("Rating must be between 0.0 and 5.0.")
        if self.total_jobs_completed == 0:
            self.rating = new_rating
        else:
            # Weighted running average
            self.rating = round(
                (self.rating * self.total_jobs_completed + new_rating) / (self.total_jobs_completed + 1), 2
            )
        if completed_job:
            self.total_jobs_completed += 1
        self.updated_at = datetime.now(timezone.utc)

    @property
    def is_active(self) -> bool:
        return self.status == WorkerStatus.ACTIVE

    @property
    def is_available(self) -> bool:
        return self.is_active and self.availability == AvailabilityStatus.AVAILABLE

    def distance_km(self, lat: float, lon: float) -> float | None:
        """Haversine distance from worker location to given coordinates."""
        if self.latitude is None or self.longitude is None:
            return None
        import math
        R = 6371.0
        lat1, lon1 = math.radians(self.latitude), math.radians(self.longitude)
        lat2, lon2 = math.radians(lat), math.radians(lon)
        dlat, dlon = lat2 - lat1, lon2 - lon1
        a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        return round(R * 2 * math.asin(math.sqrt(a)), 2)
