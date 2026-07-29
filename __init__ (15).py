"""
Async SQLAlchemy engine/session management.

NOTE ON VERIFICATION: this module (and every other file under
postgres/repositories/) requires `sqlalchemy[asyncio]` and `asyncpg`,
neither of which are installable in the sandbox this was authored in (no
network access). This code has been written carefully against the
documented SQLAlchemy 2.0 async API and reviewed by hand, but it has NOT
been executed against a real database - unlike src/domain and
src/application, which were run and unit-tested live (83/83 passing).
Run `pip install -r requirements.txt` and then the smoke check at the
bottom of this file in your own environment before trusting this in
production.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine


def build_engine(database_url: str, *, echo: bool = False, pool_size: int = 10, max_overflow: int = 20) -> AsyncEngine:
    """
    `database_url` must use the asyncpg driver, e.g.:
        postgresql+asyncpg://user:password@host:5432/dbname

    pool_size/max_overflow are deliberately explicit parameters (not
    buried in a config object) so this function's behavior is obvious
    from the call site and trivially unit-testable with different values.
    """
    return create_async_engine(
        database_url,
        echo=echo,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,  # avoids serving stale connections after DB restarts/failovers
    )


def build_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


@asynccontextmanager
async def session_scope(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """
    Standard unit-of-work context manager: commits on clean exit, rolls
    back on any exception, always closes. Every repository method call in
    a single use-case execution should ideally share one session/transaction
    (see SqlAlchemyUnitOfWork in unit_of_work.py) rather than opening a
    new one per repository call, to keep multi-step writes atomic.
    """
    session = session_factory()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def set_tenant_context(session: AsyncSession, tenant_id: str | None) -> None:
    """
    Sets the Postgres session-local variable that RLS policies key off of
    (per the session-context mechanism designed in the earlier schema
    session: `current_setting('app.current_tenant_id')`). This MUST be
    called at the start of every request-scoped session before any
    tenant-scoped query runs, or RLS will correctly deny all rows (fail
    closed) rather than leak data - so forgetting this call produces a
    loud "no rows returned" bug, not a silent cross-tenant leak.

    Passing None clears the setting, used for super-admin/platform-level
    operations that intentionally need cross-tenant visibility (those
    code paths must instead rely on the super-admin RLS policy bypass,
    not on this being unset).
    """
    from sqlalchemy import text

    if tenant_id is None:
        await session.execute(text("SELECT set_config('app.current_tenant_id', '', false)"))
    else:
        await session.execute(
            text("SELECT set_config('app.current_tenant_id', :tid, false)"), {"tid": tenant_id}
        )
