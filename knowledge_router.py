from __future__ import annotations

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Adds standard defensive HTTP headers to every response. This is the
    XSS/clickjacking half of the security spec's "CSRF / XSS" requirement;
    the CSRF half is N/A in the strict sense for this API, since CSRF
    targets cookie-authenticated browser sessions making state-changing
    requests, and this API uses bearer tokens (JWT in an Authorization
    header) and API keys (X-API-Key header) exclusively - neither is
    automatically attached by a browser to a cross-site request the way a
    cookie is, which removes the attack's precondition rather than
    requiring a CSRF token workaround. If a future admin-dashboard
    frontend ever introduces cookie-based session auth, CSRF tokens would
    need to be added at that point specifically for that auth path.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-XSS-Protection"] = "0"  # modern guidance: rely on CSP, not this legacy header's filtering
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'"
        )
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return response
