from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from src.domain.exceptions import AuthorizationError, InvariantViolationError
from src.domain.value_objects import ApiKeyHash, TenantId


class ApiKeyScope(str, Enum):
    """Coarse-grained scopes - enough for "this key can only POST /chat"
    style restrictions without building a full OAuth scopes system."""

    CHAT = "chat"
    LEAD_WRITE = "lead:write"
    LEAD_READ = "lead:read"
    KNOWLEDGE_WRITE = "knowledge:write"
    ANALYTICS_READ = "analytics:read"
    ADMIN = "admin"


@dataclass(slots=True)
class ApiKey:
    """
    A tenant-scoped API credential used by the tenant's own website/app to
    call this engine's REST API directly (as opposed to platform staff
    using JWT-authenticated admin sessions). Only the hash is ever
    persisted - see ApiKeyHash.from_plain in the application layer's
    creation use case, which is the only place the plaintext value exists,
    for the one moment it's returned to the caller.
    """

    id: str
    tenant_id: TenantId
    key_hash: ApiKeyHash
    key_prefix: str
    label: str
    scopes: tuple[ApiKeyScope, ...]
    is_active: bool
    created_at: datetime
    last_used_at: datetime | None = None
    expires_at: datetime | None = None
    revoked_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise InvariantViolationError("ApiKey.label cannot be empty.")
        if not self.scopes:
            raise InvariantViolationError("ApiKey must have at least one scope.")

    @staticmethod
    def create(
        tenant_id: TenantId,
        key_hash: ApiKeyHash,
        key_prefix: str,
        label: str,
        scopes: tuple[ApiKeyScope, ...],
        expires_at: datetime | None = None,
    ) -> "ApiKey":
        return ApiKey(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            key_hash=key_hash,
            key_prefix=key_prefix,
            label=label,
            scopes=scopes,
            is_active=True,
            created_at=datetime.now(timezone.utc),
            expires_at=expires_at,
        )

    @property
    def is_valid(self) -> bool:
        if not self.is_active or self.revoked_at is not None:
            return False
        if self.expires_at is not None and datetime.now(timezone.utc) >= self.expires_at:
            return False
        return True

    def has_scope(self, scope: ApiKeyScope) -> bool:
        return ApiKeyScope.ADMIN in self.scopes or scope in self.scopes

    def require_scope(self, scope: ApiKeyScope) -> None:
        if not self.has_scope(scope):
            raise AuthorizationError(scope.value, f"api_key:{self.key_prefix}")

    def revoke(self) -> None:
        self.is_active = False
        self.revoked_at = datetime.now(timezone.utc)

    def record_use(self) -> None:
        self.last_used_at = datetime.now(timezone.utc)
