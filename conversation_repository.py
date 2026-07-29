from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Sequence

from src.domain.entities.content_piece import ContentPiece, ContentStatus
from src.domain.entities.service_booking import BookingStatus, ServiceBooking
from src.domain.entities.vendor_profile import VendorProfile, VendorStatus
from src.domain.entities.worker_profile import AvailabilityStatus, WorkerProfile, WorkerStatus
from src.domain.value_objects import TenantId, VendorCategory, WorkerCategory
from src.domain.value_objects.identifiers import BookingId, ContentPieceId, VendorId, WorkerId


class WorkerRepository(ABC):
    @abstractmethod
    async def save(self, worker: WorkerProfile) -> None: ...

    @abstractmethod
    async def get_by_id(self, worker_id: WorkerId, tenant_id: TenantId) -> WorkerProfile | None: ...

    @abstractmethod
    async def list_by_tenant(self, tenant_id: TenantId, limit: int = 50, offset: int = 0) -> list[WorkerProfile]: ...

    @abstractmethod
    async def find_available(
        self,
        tenant_id: TenantId,
        category: WorkerCategory,
        city: str,
        min_rating: float = 0.0,
        max_daily_rate: float | None = None,
        limit: int = 10,
    ) -> list[WorkerProfile]: ...

    @abstractmethod
    async def count_by_tenant(self, tenant_id: TenantId) -> int: ...

    @abstractmethod
    async def find_by_phone(self, phone: str, tenant_id: TenantId) -> WorkerProfile | None: ...


class VendorRepository(ABC):
    @abstractmethod
    async def save(self, vendor: VendorProfile) -> None: ...

    @abstractmethod
    async def get_by_id(self, vendor_id: VendorId, tenant_id: TenantId) -> VendorProfile | None: ...

    @abstractmethod
    async def list_by_tenant(
        self,
        tenant_id: TenantId,
        status: VendorStatus | None = None,
        category: VendorCategory | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[VendorProfile]: ...

    @abstractmethod
    async def find_by_phone(self, phone: str, tenant_id: TenantId) -> VendorProfile | None: ...

    @abstractmethod
    async def find_by_email(self, email: str, tenant_id: TenantId) -> VendorProfile | None: ...

    @abstractmethod
    async def count_by_status(self, tenant_id: TenantId, status: VendorStatus) -> int: ...


class ContentPieceRepository(ABC):
    @abstractmethod
    async def save(self, content: ContentPiece) -> None: ...

    @abstractmethod
    async def get_by_id(self, content_id: ContentPieceId, tenant_id: TenantId) -> ContentPiece | None: ...

    @abstractmethod
    async def list_by_tenant(
        self,
        tenant_id: TenantId,
        status: ContentStatus | None = None,
        platform: str | None = None,
        campaign_name: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ContentPiece]: ...

    @abstractmethod
    async def list_scheduled(self, tenant_id: TenantId) -> list[ContentPiece]: ...

    @abstractmethod
    async def count_by_tenant(self, tenant_id: TenantId) -> int: ...


class ServiceBookingRepository(ABC):
    @abstractmethod
    async def save(self, booking: ServiceBooking) -> None: ...

    @abstractmethod
    async def get_by_id(self, booking_id: BookingId, tenant_id: TenantId) -> ServiceBooking | None: ...

    @abstractmethod
    async def list_by_tenant(
        self,
        tenant_id: TenantId,
        status: BookingStatus | None = None,
        worker_id: WorkerId | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ServiceBooking]: ...

    @abstractmethod
    async def count_by_status(self, tenant_id: TenantId, status: BookingStatus) -> int: ...

    @abstractmethod
    async def get_active_for_worker(self, worker_id: WorkerId, tenant_id: TenantId) -> list[ServiceBooking]: ...
