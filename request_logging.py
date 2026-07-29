from __future__ import annotations

from fastapi import Depends, HTTPException, status

from src.domain.entities import User
from src.presentation.api.v1.dependencies.jwt_auth import get_current_user


async def require_tenant_scoped_user(current_user: User = Depends(get_current_user)) -> User:
    """
    Use on any route that derives tenant_id implicitly from
    current_user.tenant_id (most tenant-dashboard routes) - rejects super
    admins with a clear 400 instead of letting `current_user.tenant_id.value`
    raise AttributeError further down in the handler. Routes that DO need
    to support super admins acting on an explicit tenant (e.g. a
    platform-wide admin view) should take tenant_id as an explicit path/
    query parameter instead and use get_current_user directly with that
    parameter, not this dependency.
    """
    if current_user.tenant_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="This route requires a tenant-scoped user.")
    return current_user
