from __future__ import annotations

from src.application.dto.auth_dto import (
    CreateUserRequestDTO,
    LoginResponseDTO,
    RefreshRequestDTO,
)
from src.application.interfaces import PasswordHasherPort, TokenServicePort
from src.domain.entities import AuditAction, AuditLogEntry, User
from src.domain.exceptions import AuthenticationError, EntityAlreadyExistsError, EntityNotFoundError
from src.domain.repositories import AuditLogRepository, TenantRepository, UserRepository
from src.domain.value_objects import Email, TenantId, UserId

_ACCESS_TOKEN_TTL_SECONDS = 3600
_REFRESH_TOKEN_TTL_SECONDS = 60 * 60 * 24 * 14


class RefreshTokenUseCase:
    """
    Exchanges a valid refresh token for a new access token. Re-fetches the
    user (rather than trusting stale claims in the refresh token) so a
    deactivated/role-changed user is rejected immediately rather than only
    once their old access token expires.
    """

    def __init__(self, user_repo: UserRepository, token_service: TokenServicePort) -> None:
        self._users = user_repo
        self._tokens = token_service

    async def execute(self, request: RefreshRequestDTO) -> LoginResponseDTO:
        claims = self._tokens.verify_token(request.refresh_token)
        if claims.get("type") != "refresh":
            raise AuthenticationError("Provided token is not a refresh token.")

        user_id = UserId(claims["sub"])
        tenant_id_claim = claims.get("tenant_id")
        tenant_id = TenantId(tenant_id_claim) if tenant_id_claim else None

        user = await self._users.get_by_id(user_id, tenant_id)
        if user is None or not user.is_active:
            raise AuthenticationError("User no longer exists or is inactive.")

        new_claims = {"role": user.role.value, "tenant_id": user.tenant_id.value if user.tenant_id else None}
        access_token = self._tokens.issue_access_token(user.id.value, new_claims, _ACCESS_TOKEN_TTL_SECONDS)
        refresh_token = self._tokens.issue_refresh_token(user.id.value, _REFRESH_TOKEN_TTL_SECONDS, new_claims)

        return LoginResponseDTO(
            access_token=access_token,
            refresh_token=refresh_token,
            user_id=user.id.value,
            role=user.role,
            tenant_id=user.tenant_id.value if user.tenant_id else None,
            expires_in_seconds=_ACCESS_TOKEN_TTL_SECONDS,
        )


class CreateUserUseCase:
    """
    Creates a new team-member user within a tenant (or, when tenant_id is
    None and the acting user is a super admin, a platform-level user).
    RBAC is enforced here via User.require() - the same permission table
    the domain entity uses everywhere else, so this use case can't drift
    from what the API layer's dependency-injection checks already assume.
    """

    def __init__(
        self,
        user_repo: UserRepository,
        tenant_repo: TenantRepository,
        audit_repo: AuditLogRepository,
        password_hasher: PasswordHasherPort,
    ) -> None:
        self._users = user_repo
        self._tenants = tenant_repo
        self._audit = audit_repo
        self._hasher = password_hasher

    async def execute(self, request: CreateUserRequestDTO, acting_user: User) -> User:
        acting_user.require("tenant.manage_users", "user")

        target_tenant_id = TenantId(request.tenant_id) if request.tenant_id else None
        if target_tenant_id is not None:
            tenant = await self._tenants.get_by_id(target_tenant_id)
            if tenant is None:
                raise EntityNotFoundError("Tenant", request.tenant_id)
            if not acting_user.belongs_to_tenant(target_tenant_id):
                from src.domain.exceptions import TenantIsolationViolationError

                raise TenantIsolationViolationError(
                    str(acting_user.tenant_id), request.tenant_id, "user_creation"
                )
            seat_limit = tenant.limits.max_team_users
            current_seats = len(await self._users.list_by_tenant(target_tenant_id, limit=100_000))
            if current_seats >= seat_limit:
                from src.domain.exceptions import QuotaExceededError

                raise QuotaExceededError("team_users", seat_limit, current_seats)

        email = Email(request.email)
        if await self._users.email_exists(email, target_tenant_id):
            raise EntityAlreadyExistsError("User", request.email)

        password_hash = self._hasher.hash(request.password)
        new_user = User.create(email, request.full_name, request.role, password_hash, target_tenant_id)
        await self._users.save(new_user)

        await self._audit.add(AuditLogEntry.create(
            AuditAction.USER_CREATED,
            "user", tenant_id=target_tenant_id, actor_user_id=acting_user.id.value,
            resource_id=new_user.id.value, details={"created_email": request.email, "role": request.role.value},
        ))
        return new_user
