"""
FastAPI application factory.

VERIFICATION NOTE: requires `fastapi` and `uvicorn`, not installable in
this sandbox (no network access). Written against the documented FastAPI
API and reviewed by hand, including explicit cross-checks of every DTO
field name and use-case constructor signature this layer calls against
the live, tested application layer (83/83 tests passing) - but this
module itself has not been executed. See README.md for the full
verification status of every layer.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from src.presentation.api.v1.dependencies.container import get_cache, get_settings
from src.presentation.api.v1.middleware.exception_handlers import register_exception_handlers
from src.presentation.api.v1.middleware.rate_limit import RateLimitMiddleware
from src.presentation.api.v1.middleware.request_logging import RequestLoggingMiddleware
from src.presentation.api.v1.middleware.security_headers import SecurityHeadersMiddleware
from src.presentation.api.v1.routers import (
    agent_router,
    analytics_router,
    auth_router,
    chat_router,
    content_messaging_router,
    knowledge_router,
    lead_router,
    memory_router,
)
from src.presentation.api.v1.routers.marketing_router import router as marketing_router
from src.presentation.api.v1.routers.support_router import router as support_router
from src.presentation.api.v1.routers.vendor_router import router as vendor_router
from src.presentation.api.v1.routers.matching_router import router as matching_router
from src.presentation.api.v1.routers.qualification_router import router as qualification_router
from src.presentation.api.v1.routers.analytics_ai_router import router as analytics_ai_router


def create_app() -> FastAPI:
    settings = get_settings()

    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )

    app = FastAPI(
        title="Multi-Tenant AI Agent Platform",
        description=(
            "Standalone AI microservice powering multiple white-labeled agents "
            "(e.g. Apna Mestri, ChooseAgain.in) from one Clean-Architecture engine. "
            "See /docs for the full interactive API reference."
        ),
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    register_exception_handlers(app)

    # Middleware order matters: Starlette applies middleware in REVERSE
    # of the order added (the last one added wraps closest to the route
    # handler). We want, from outermost to innermost:
    #   CORS -> SecurityHeaders -> RequestLogging -> RateLimit -> route
    # so add() calls below are in the REVERSE of that list.
    app.add_middleware(RateLimitMiddleware, cache=get_cache(), requests_per_minute=settings.rate_limit_requests_per_minute)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "X-API-Key", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "X-RateLimit-Limit", "X-RateLimit-Remaining"],
    )

    api_v1_prefix = "/api/v1"
    app.include_router(chat_router, prefix=api_v1_prefix)
    app.include_router(auth_router, prefix=api_v1_prefix)
    app.include_router(agent_router, prefix=api_v1_prefix)
    app.include_router(lead_router, prefix=api_v1_prefix)
    app.include_router(memory_router, prefix=api_v1_prefix)
    app.include_router(knowledge_router, prefix=api_v1_prefix)
    app.include_router(analytics_router, prefix=api_v1_prefix)
    app.include_router(content_messaging_router, prefix=api_v1_prefix)
    app.include_router(marketing_router, prefix=api_v1_prefix)
    app.include_router(support_router, prefix=api_v1_prefix)
    app.include_router(vendor_router, prefix=api_v1_prefix)
    app.include_router(matching_router, prefix=api_v1_prefix)
    app.include_router(qualification_router, prefix=api_v1_prefix)
    app.include_router(analytics_ai_router, prefix=api_v1_prefix)

    @app.get("/health", tags=["Health"], summary="Liveness/readiness probe")
    async def health() -> dict:
        """
        Deliberately does NOT check downstream dependencies (DB, Redis,
        Pinecone) - a liveness probe should report whether THIS process
        is alive and able to serve requests, not whether every dependency
        is healthy (that's what causes cascading restarts when a single
        downstream blips). AWS ECS/Kubernetes readiness probes that need
        deeper checks should hit a separate /health/ready endpoint - not
        implemented here, since it depends on which orchestrator-specific
        behavior is wanted (e.g. whether a DB outage should pull the pod
        out of rotation or not is an operational policy decision, not a
        property of the API itself).
        """
        return {"status": "ok"}

    # Admin dashboard: a single static HTML/JS app (no build step) that
    # talks to this same API via fetch() - see
    # src/presentation/admin/static/index.html. Mounted at /admin so it
    # never collides with the /api/v1/* routes above; html=True serves
    # index.html for the bare /admin path.
    import os

    admin_static_dir = os.path.join(os.path.dirname(__file__), "..", "admin", "static")
    app.mount("/admin", StaticFiles(directory=admin_static_dir, html=True), name="admin")

    return app


app = create_app()
