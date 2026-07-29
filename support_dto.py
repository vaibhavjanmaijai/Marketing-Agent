from __future__ import annotations

from dataclasses import dataclass

from src.domain.value_objects import UserRole


@dataclass(frozen=True, slots=True)
class LoginRequestDTO:
    email: str
    password: str
    tenant_slug: str | None = None  # None for super-admin login


@dataclass(frozen=True, slots=True)
class LoginResponseDTO:
    access_token: str
    refresh_token: str
    user_id: str
    role: UserRole
    tenant_id: str | None
    expires_in_seconds: int


@dataclass(frozen=True, slots=True)
class RefreshRequestDTO:
    refresh_token: str


@dataclass(frozen=True, slots=True)
class CreateUserRequestDTO:
    acting_user_id: str
    tenant_id: str | None
    email: str
    full_name: str
    password: str
    role: UserRole


@dataclass(frozen=True, slots=True)
class CreateTenantRequestDTO:
    """Super-admin-only: provision a brand-new tenant plus its first
    tenant_admin user in one transaction-shaped use case call."""

    acting_super_admin_id: str
    company_name: str
    slug: str
    admin_email: str
    admin_full_name: str
    admin_password: str
    primary_color: str = "#1A1A2E"
    secondary_color: str = "#E94560"
