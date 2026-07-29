from __future__ import annotations

from types import TracebackType

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.infrastructure.persistence.postgres.session import set_tenant_context


class SqlAlchemyUnitOfWork:
    """
    Wraps one AsyncSession as a single transaction shared across however
    many repository calls a use case needs to make. Repositories
    constructed via `uow.session` all write through the same session, so
    `await uow.commit()` either commits everything or (on exception)
    nothing is committed at all - this matters for, e.g.,
    ChatOrchestrationUseCase, which appends a message AND records an
    analytics event AND potentially saves a conversation status change in
    one logical chat turn.

    Usage:
        async with SqlAlchemyUnitOfWork(session_factory, tenant_id) as uow:
            await SqlAlchemyConversationRepository(uow.session).append_message(...)
            await SqlAlchemyAnalyticsRepository(uow.session).record(...)
            await uow.commit()
        # rolls back automatically if commit() was never reached
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession], tenant_id: str | None) -> None:
        self._session_factory = session_factory
        self._tenant_id = tenant_id
        self.session: AsyncSession | None = None
        self._committed = False

    async def __aenter__(self) -> "SqlAlchemyUnitOfWork":
        self.session = self._session_factory()
        await set_tenant_context(self.session, self._tenant_id)
        self._committed = False
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        assert self.session is not None
        try:
            if exc_type is not None or not self._committed:
                await self.session.rollback()
        finally:
            await self.session.close()
            self.session = None

    async def commit(self) -> None:
        assert self.session is not None
        await self.session.commit()
        self._committed = True

    async def rollback(self) -> None:
        assert self.session is not None
        await self.session.rollback()
