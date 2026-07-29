from __future__ import annotations

from typing import AsyncIterator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.presentation.api.v1.dependencies.container import (
    RequestScopedRepositories,
    get_session_factory,
)


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """
    Opens one session per request, sets the RLS tenant context from
    whatever `request.state.tenant_id` the auth dependency populated
    earlier in the dependency chain (see api_key_auth.py /
    jwt_auth.py - both set this before route handlers run), commits on
    clean exit, rolls back on exception.

    IMPORTANT ORDERING: auth dependencies MUST run before this one for
    `request.state.tenant_id` to be populated. FastAPI resolves
    Depends() in the order routes declare them, so every protected route
    in routers/*.py takes the auth dependency as an earlier parameter
    than this session dependency (or transitively via Depends chains
    here) - getting this backwards means RLS silently denies all rows
    (fails closed, per session.py's set_tenant_context docstring) rather
    than leaking data, but it would still break every protected endpoint,
    so router tests should catch this immediately if it regresses.
    """
    from src.infrastructure.persistence.postgres.session import set_tenant_context

    session_factory = get_session_factory()
    session = session_factory()
    try:
        tenant_id = getattr(request.state, "tenant_id", None)
        await set_tenant_context(session, tenant_id)
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def get_repositories(
    session: AsyncSession = Depends(get_db_session),
) -> RequestScopedRepositories:
    return RequestScopedRepositories.build(session)
