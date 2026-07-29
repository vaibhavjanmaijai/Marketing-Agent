from __future__ import annotations

from src.application.dto.auth_dto import LoginRequestDTO, LoginResponseDTO
from src.application.interfaces import CachePort, PasswordHasherPort, TokenServicePort
from src.domain.entities import AuditAction, AuditLogEntry
from src.domain.exceptions import AuthenticationError, QuotaExceededError
from src.domain.repositories import AuditLogRepository, TenantRepository, UserRepository
from src.domain.value_objects import Email, TenantId

_ACCESS_TOKEN_TTL_SECONDS = 3600
_REFRESH_TOKEN_TTL_SECONDS = 60 * 60 * 24 * 14
_MAX_LOGIN_ATTEMPTS_PER_WINDOW = 5
_LOGIN_RATE_LIMIT_WINDOW_SECONDS = 15 * 60


class LoginUseCase:
    """
    Authenticates a user by email+password (scoped to a tenant via slug,
    or unscoped for super admins) and issues a JWT pair.

    Brute-force protection: failed attempts are rate-limited per
    (email, tenant_slug) via the cache port, independent of whether the
    account exists - this prevents using login timing/lockout behavior to
    enumerate which emails are registered.
    """

    def __init__(
        self,
        user_repo: UserRepository,
        tenant_repo: TenantRepository,
        audit_repo: AuditLogRepository,
        password_hasher: PasswordHasherPort,
        token_service: TokenServicePort,
        cache: CachePort,
    ) -> None:
        self._users = user_repo
        self._tenants = tenant_repo
        self._audit = audit_repo
        self._hasher = password_hasher
        self._tokens = token_service
        self._cache = cache

    async def execute(self, request: LoginRequestDTO) -> LoginResponseDTO:
        rate_limit_key = f"login_attempts:{request.tenant_slug or 'platform'}:{request.email.lower()}"
        attempts = await self._cache.increment(rate_limit_key, ttl_seconds=_LOGIN_RATE_LIMIT_WINDOW_SECONDS)
        if attempts > _MAX_LOGIN_ATTEMPTS_PER_WINDOW:
            raise QuotaExceededError("login_attempts", _MAX_LOGIN_ATTEMPTS_PER_WINDOW, attempts)

        try:
            email = Email(request.email)
        except Exception:
            raise AuthenticationError("Invalid email or password.")

        tenant_id: TenantId | None = None
        if request.tenant_slug:
            tenant = await self._tenants.get_by_slug(request.tenant_slug)
            if tenant is None:
                raise AuthenticationError("Invalid email or password.")
            if not tenant.is_operational:
                raise AuthenticationError("This account is currently suspended.")
            tenant_id = tenant.id

        if tenant_id is not None:
            user = await self._users.get_by_email(email, tenant_id)
        else:
            user = await self._users.get_super_admin_by_email(email)

        if user is None or not user.is_active:
            await self._audit.add(AuditLogEntry.create(
                AuditAction.USER_LOGIN_FAILED, "user", tenant_id=tenant_id,
                details={"email": request.email, "reason": "not_found_or_inactive"},
            ))
            raise AuthenticationError("Invalid email or password.")

        if not self._hasher.verify(request.password, user.password_hash):
            await self._audit.add(AuditLogEntry.create(
                AuditAction.USER_LOGIN_FAILED, "user", tenant_id=tenant_id,
                actor_user_id=user.id.value, details={"reason": "bad_password"},
            ))
            raise AuthenticationError("Invalid email or password.")

        # Successful login: clear the rate-limit counter so the legitimate
        # user isn't penalized for earlier mistyped attempts.
        await self._cache.delete(rate_limit_key)

        user.record_login()
        await self._users.save(user)

        claims = {
            "role": user.role.value,
            "tenant_id": user.tenant_id.value if user.tenant_id else None,
        }
        access_token = self._tokens.issue_access_token(user.id.value, claims, _ACCESS_TOKEN_TTL_SECONDS)
        refresh_token = self._tokens.issue_refresh_token(user.id.value, _REFRESH_TOKEN_TTL_SECONDS, claims)

        await self._audit.add(AuditLogEntry.create(
            AuditAction.USER_LOGIN, "user", tenant_id=user.tenant_id, actor_user_id=user.id.value,
        ))

        return LoginResponseDTO(
            access_token=access_token,
            refresh_token=refresh_token,
            user_id=user.id.value,
            role=user.role,
            tenant_id=user.tenant_id.value if user.tenant_id else None,
            expires_in_seconds=_ACCESS_TOKEN_TTL_SECONDS,
        )
