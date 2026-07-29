from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.domain.entities import User
from src.domain.exceptions import AuthenticationError
from src.domain.value_objects import TenantId, UserId
from src.presentation.api.v1.dependencies.container import get_session_factory, get_token_service

_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> User:
    """
    Verifies the JWT, then loads the User fresh from the database (never
    trusts stale role/is_active claims baked into the token) - mirrors
    RefreshTokenUseCase's same defensive re-fetch for the same reason: a
    deactivated or role-changed user must be rejected immediately, not
    only once their token naturally expires.

    Deliberately does NOT depend on get_db_session: this dependency runs
    BEFORE route handlers' own repository dependencies, and its job
    includes setting request.state.tenant_id, which get_db_session reads
    to establish the RLS context for the route handler's actual work.
    Sharing one session between "the dependency that determines the
    tenant" and "the session that gets RLS-scoped to that tenant" would
    create a chicken-and-egg ordering problem - this function opens its
    own short-lived session scoped with the claimed tenant_id (read
    directly from the verified JWT claims, not guessed), does the one
    user lookup, and closes it. The route handler's own get_db_session
    call afterward opens the real request-scoped session against
    request.state.tenant_id, which by then is reliably set.
    """
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token.")

    token_service = get_token_service()
    try:
        claims = token_service.verify_token(credentials.credentials)
    except AuthenticationError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    if claims.get("type") != "access":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Provided token is not an access token.")

    user_id = UserId(claims["sub"])
    tenant_id_claim = claims.get("tenant_id")
    tenant_id = TenantId(tenant_id_claim) if tenant_id_claim else None

    # This is the single point that determines request.state.tenant_id
    # for the rest of the request - every downstream get_db_session call
    # (used by the route handler's own repositories) reads it from here.
    request.state.tenant_id = tenant_id_claim

    from src.infrastructure.persistence.postgres.repositories import SqlAlchemyUserRepository
    from src.infrastructure.persistence.postgres.session import set_tenant_context

    session_factory = get_session_factory()
    session = session_factory()
    try:
        await set_tenant_context(session, tenant_id_claim)
        user = await SqlAlchemyUserRepository(session).get_by_id(user_id, tenant_id)
    finally:
        await session.close()

    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="User no longer exists or is inactive.")

    return user


async def require_super_admin(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.can("platform.manage_tenants"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Super admin access required.")
    return current_user
