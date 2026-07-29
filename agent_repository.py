from __future__ import annotations

from src.domain.entities.content_piece import ContentPiece, ContentStatus
from src.domain.entities.service_booking import BookingStatus, ServiceBooking
from src.domain.entities.vendor_profile import VendorProfile, VendorStatus
from src.domain.entities.worker_profile import WorkerProfile
from src.domain.repositories.phase2_repositories import (
    ContentPieceRepository,
    ServiceBookingRepository,
    VendorRepository,
    WorkerRepository,
)
from src.domain.value_objects import TenantId, VendorCategory, WorkerCategory
from src.domain.value_objects.identifiers import BookingId, ContentPieceId, VendorId, WorkerId


class InMemoryWorkerRepository(WorkerRepository):
    def __init__(self) -> None:
        self._store: dict[str, WorkerProfile] = {}

    async def save(self, worker: WorkerProfile) -> None:
        self._store[worker.id.value] = worker

    async def get_by_id(self, worker_id: WorkerId, tenant_id: TenantId) -> WorkerProfile | None:
        w = self._store.get(worker_id.value)
        return w if w and w.tenant_id == tenant_id else None

    async def list_by_tenant(self, tenant_id: TenantId, limit: int = 50, offset: int = 0) -> list[WorkerProfile]:
        return [w for w in self._store.values() if w.tenant_id == tenant_id][offset:offset + limit]

    async def find_available(
        self,
        tenant_id: TenantId,
        category: WorkerCategory,
        city: str,
        min_rating: float = 0.0,
        max_daily_rate: float | None = None,
        limit: int = 10,
    ) -> list[WorkerProfile]:
        results = [
            w for w in self._store.values()
            if w.tenant_id == tenant_id
            and w.category == category
            and w.city.lower() == city.lower()
            and w.is_available
            and w.rating >= min_rating
            and (max_daily_rate is None or w.daily_rate_min <= max_daily_rate)
        ]
        results.sort(key=lambda w: (-w.rating, w.daily_rate_min))
        return results[:limit]

    async def count_by_tenant(self, tenant_id: TenantId) -> int:
        return sum(1 for w in self._store.values() if w.tenant_id == tenant_id)

    async def find_by_phone(self, phone: str, tenant_id: TenantId) -> WorkerProfile | None:
        return next(
            (w for w in self._store.values() if w.phone == phone and w.tenant_id == tenant_id),
            None,
        )


class InMemoryVendorRepository(VendorRepository):
    def __init__(self) -> None:
        self._store: dict[str, VendorProfile] = {}

    async def save(self, vendor: VendorProfile) -> None:
        self._store[vendor.id.value] = vendor

    async def get_by_id(self, vendor_id: VendorId, tenant_id: TenantId) -> VendorProfile | None:
        v = self._store.get(vendor_id.value)
        return v if v and v.tenant_id == tenant_id else None

    async def list_by_tenant(
        self,
        tenant_id: TenantId,
        status: VendorStatus | None = None,
        category: VendorCategory | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[VendorProfile]:
        results = [
            v for v in self._store.values()
            if v.tenant_id == tenant_id
            and (status is None or v.status == status)
            and (category is None or v.category == category)
        ]
        return results[offset:offset + limit]

    async def find_by_phone(self, phone: str, tenant_id: TenantId) -> VendorProfile | None:
        return next(
            (v for v in self._store.values() if v.phone == phone and v.tenant_id == tenant_id),
            None,
        )

    async def find_by_email(self, email: str, tenant_id: TenantId) -> VendorProfile | None:
        return next(
            (v for v in self._store.values() if v.email == email and v.tenant_id == tenant_id),
            None,
        )

    async def count_by_status(self, tenant_id: TenantId, status: VendorStatus) -> int:
        return sum(
            1 for v in self._store.values()
            if v.tenant_id == tenant_id and v.status == status
        )


class InMemoryContentPieceRepository(ContentPieceRepository):
    def __init__(self) -> None:
        self._store: dict[str, ContentPiece] = {}

    async def save(self, content: ContentPiece) -> None:
        self._store[content.id.value] = content

    async def get_by_id(self, content_id: ContentPieceId, tenant_id: TenantId) -> ContentPiece | None:
        c = self._store.get(content_id.value)
        return c if c and c.tenant_id == tenant_id else None

    async def list_by_tenant(
        self,
        tenant_id: TenantId,
        status: ContentStatus | None = None,
        platform: str | None = None,
        campaign_name: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ContentPiece]:
        results = [
            c for c in self._store.values()
            if c.tenant_id == tenant_id
            and (status is None or c.status == status)
            and (platform is None or c.platform.value == platform)
            and (campaign_name is None or c.campaign_name == campaign_name)
        ]
        results.sort(key=lambda c: c.created_at, reverse=True)
        return results[offset:offset + limit]

    async def list_scheduled(self, tenant_id: TenantId) -> list[ContentPiece]:
        from src.domain.entities.content_piece import ContentStatus as CS
        return [
            c for c in self._store.values()
            if c.tenant_id == tenant_id and c.status == CS.SCHEDULED
        ]

    async def count_by_tenant(self, tenant_id: TenantId) -> int:
        return sum(1 for c in self._store.values() if c.tenant_id == tenant_id)


class InMemoryServiceBookingRepository(ServiceBookingRepository):
    def __init__(self) -> None:
        self._store: dict[str, ServiceBooking] = {}

    async def save(self, booking: ServiceBooking) -> None:
        self._store[booking.id.value] = booking

    async def get_by_id(self, booking_id: BookingId, tenant_id: TenantId) -> ServiceBooking | None:
        b = self._store.get(booking_id.value)
        return b if b and b.tenant_id == tenant_id else None

    async def list_by_tenant(
        self,
        tenant_id: TenantId,
        status: BookingStatus | None = None,
        worker_id: WorkerId | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ServiceBooking]:
        results = [
            b for b in self._store.values()
            if b.tenant_id == tenant_id
            and (status is None or b.status == status)
            and (worker_id is None or b.worker_id == worker_id)
        ]
        results.sort(key=lambda b: b.created_at, reverse=True)
        return results[offset:offset + limit]

    async def count_by_status(self, tenant_id: TenantId, status: BookingStatus) -> int:
        return sum(
            1 for b in self._store.values()
            if b.tenant_id == tenant_id and b.status == status
        )

    async def get_active_for_worker(self, worker_id: WorkerId, tenant_id: TenantId) -> list[ServiceBooking]:
        active_statuses = {
            BookingStatus.WORKER_ASSIGNED, BookingStatus.CONFIRMED, BookingStatus.IN_PROGRESS
        }
        return [
            b for b in self._store.values()
            if b.tenant_id == tenant_id
            and b.worker_id == worker_id
            and b.status in active_statuses
        ]
