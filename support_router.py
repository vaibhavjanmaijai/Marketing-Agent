from __future__ import annotations

import logging
import time
import uuid

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

logger = logging.getLogger("ai_engine.access")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """
    Assigns a request ID (or reuses an inbound X-Request-ID, so requests
    can be traced across a frontend -> this API -> any downstream call
    chain), logs method/path/status/duration for every request, and
    returns the request ID in the response so a client/support ticket can
    reference the exact request when reporting an issue.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = request_id
        start = time.monotonic()

        response = await call_next(request)

        duration_ms = (time.monotonic() - start) * 1000
        response.headers["X-Request-ID"] = request_id

        tenant_id = getattr(request.state, "tenant_id", None)
        logger.info(
            "%s %s -> %d (%.1fms) request_id=%s tenant_id=%s",
            request.method, request.url.path, response.status_code, duration_ms, request_id, tenant_id,
        )
        return response
