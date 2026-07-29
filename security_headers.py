from __future__ import annotations

from fastapi import Header, HTTPException, Request, status

from src.domain.entities import ApiKey, ApiKeyScope
from src.domain.value_objects import ApiKeyHash
from src.presentation.api.v1.dependencies.container import get_session_factory


async def get_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> ApiKey:
    """
    Resolves and validates the X-API-Key header used by a tenant's own
    website/app to call this engine directly (as distinct from
    get_current_user's JWT path, used by admin-dashboard human sessions).
    Sets request.state.tenant_id from the resolved key's tenant_id -
    exactly the same role get_current_user plays for the JWT path, so
    get_db_session works identically regardless of which auth method
    protected the route.
    """
    if not x_api_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Missing X-API-Key header.")

    key_hash = ApiKeyHash.from_raw_string(x_api_key)

    from src.infrastructure.persistence.postgres.repositories import SqlAlchemyApiKeyRepository
    from src.infrastructure.persistence.postgres.session import set_tenant_context

    session_factory = get_session_factory()
    session = session_factory()
    try:
        # No tenant context is known yet at the start of this lookup -
        # get_by_hash's contract (see ApiKeyRepository.get_by_hash
        # docstring) is explicit that this one lookup is intentionally
        # unscoped, since the key itself is what tells us the tenant. The
        # api_keys table's RLS allows this because the lookup runs before
        # any tenant context is set on the session at all - the row is
        # found by hash, not by tenant filter.
        repo = SqlAlchemyApiKeyRepository(session)
        api_key = await repo.get_by_hash(key_hash)

        if api_key is None or not api_key.is_valid:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired API key.")

        request.state.tenant_id = api_key.tenant_id.value

        # Now that we know the tenant, set RLS context before the write
        # that records last-used-at, so this save() goes through the
        # normal tenant-scoped policy rather than relying on any
        # unscoped-write allowance.
        await set_tenant_context(session, api_key.tenant_id.value)
        api_key.record_use()
        await repo.save(api_key)
        await session.commit()
    except HTTPException:
        await session.rollback()
        raise
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()

    return api_key


def require_scope(scope: ApiKeyScope):
    """
    Returns a FastAPI dependency that enforces a specific scope on top of
    get_api_key - usage: `Depends(require_scope(ApiKeyScope.CHAT))`. A
    factory function (not a single dependency) because different routes
    need different scopes, and this keeps the scope check declarative at
    each route rather than duplicating get_api_key's body per scope.
    """

    async def dependency(request: Request, x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> ApiKey:
        api_key = await get_api_key(request, x_api_key)
        if not api_key.has_scope(scope):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, detail=f"This API key does not have the '{scope.value}' scope."
            )
        return api_key

    return dependency
