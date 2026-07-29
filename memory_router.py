from __future__ import annotations

import logging

from fastapi import Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from src.application.interfaces import CachePort

logger = logging.getLogger(__name__)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Fixed-window rate limiting keyed by client IP. Uses CachePort.increment's
    atomic INCR+EXPIRE-once semantics (see RedisCache.increment's
    docstring), the same primitive LoginUseCase's brute-force lockout
    relies on, so this middleware and that use case compose without
    double-counting or resetting each other's windows.

    IMPORTANT LIMITATION: ASGI middleware runs BEFORE FastAPI resolves a
    route's Depends() chain, so request.state.tenant_id (set by
    get_current_user / get_api_key) is NOT yet available here - this
    middleware can only ever see raw connection info (client IP), never
    the authenticated tenant. Per-tenant quotas that need to key off
    tenant_id (e.g. a stricter limit specifically on /chat volume) must
    be enforced inside the route handler or use case itself, after auth
    has run - exactly the pattern LoginUseCase already uses for its own
    per-email rate limit, and the pattern ChatOrchestrationUseCase uses
    for its monthly-conversation quota. This middleware's IP-based limit
    is a coarse, cheap first line of defense (e.g. against basic scripted
    abuse) layered underneath those more precise, tenant-aware checks -
    not a replacement for them.
    """

    def __init__(self, app, cache: CachePort, requests_per_minute: int = 60) -> None:
        super().__init__(app)
        self._cache = cache
        self._limit = requests_per_minute

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Health checks and docs should never be rate-limited - they're
        # not tenant traffic and limiting them could break uptime
        # monitoring or make the Swagger UI flaky under load testing.
        if request.url.path in ("/health", "/docs", "/openapi.json", "/redoc"):
            return await call_next(request)

        client_key = self._resolve_client_key(request)
        rate_key = f"ratelimit:{client_key}"

        try:
            current_count = await self._cache.increment(rate_key, ttl_seconds=60)
        except Exception:  # noqa: BLE001 - a Redis outage must not take
            # down the whole API; fail open on rate limiting specifically,
            # since the alternative (failing closed) would make a Redis
            # blip a platform-wide outage for a feature that exists to
            # prevent abuse, not to enforce correctness.
            logger.warning("Rate limit check failed (cache unavailable), allowing request through.")
            return await call_next(request)

        if current_count > self._limit:
            return Response(
                content='{"code":"RATE_LIMIT_EXCEEDED","message":"Too many requests. Please slow down.","details":{}}',
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                media_type="application/json",
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self._limit)
        response.headers["X-RateLimit-Remaining"] = str(max(0, self._limit - current_count))
        return response

    @staticmethod
    def _resolve_client_key(request: Request) -> str:
        # See class docstring: tenant_id is never populated at this point
        # in the request lifecycle under FastAPI's standard ASGI
        # middleware ordering, so this is always IP-based today. The
        # getattr lookup is kept (rather than removed) only so this
        # method requires no change if some future mechanism (e.g. an
        # API-key check done directly at the ASGI middleware level
        # instead of as a route Depends()) ever does populate it earlier.
        tenant_id = getattr(request.state, "tenant_id", None)
        if tenant_id:
            return f"tenant:{tenant_id}"
        client_host = request.client.host if request.client else "unknown"
        return f"ip:{client_host}"
