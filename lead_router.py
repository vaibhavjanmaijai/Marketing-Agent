from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.domain.exceptions import (
    AuthenticationError,
    AuthorizationError,
    DomainException,
    EntityAlreadyExistsError,
    EntityNotFoundError,
    InvalidStateTransitionError,
    InvariantViolationError,
    PromptInjectionDetectedError,
    QuotaExceededError,
    TenantIsolationViolationError,
)

logger = logging.getLogger(__name__)

# Every DomainException subclass maps to exactly one HTTP status here -
# this table is the single source of truth for that mapping, so adding a
# new domain exception type means adding one line here, not hunting
# through route handlers for ad-hoc try/except blocks.
_STATUS_BY_EXCEPTION: dict[type[DomainException], int] = {
    EntityNotFoundError: 404,
    EntityAlreadyExistsError: 409,
    InvariantViolationError: 422,
    InvalidStateTransitionError: 409,
    AuthenticationError: 401,
    AuthorizationError: 403,
    TenantIsolationViolationError: 403,
    QuotaExceededError: 429,
    PromptInjectionDetectedError: 400,
}
_DEFAULT_STATUS = 400


def _status_for(exc: DomainException) -> int:
    for exc_type, status_code in _STATUS_BY_EXCEPTION.items():
        if isinstance(exc, exc_type):
            return status_code
    return _DEFAULT_STATUS


def register_exception_handlers(app: FastAPI) -> None:

    @app.exception_handler(DomainException)
    async def handle_domain_exception(request: Request, exc: DomainException) -> JSONResponse:
        status_code = _status_for(exc)
        # 401/403/404/409/422/429 are all expected, routine outcomes of
        # normal API usage (bad credentials, missing resource, quota hit)
        # - log at INFO. Anything mapped to the 400 default bucket that
        # isn't explicitly one of the known types above gets a WARNING,
        # since it indicates a domain exception type this table hasn't
        # been taught to handle yet.
        if type(exc) in _STATUS_BY_EXCEPTION:
            logger.info("Domain exception handled: %s - %s", exc.code, exc.message)
        else:
            logger.warning("Unmapped domain exception, using default status: %s - %s", exc.code, exc.message)
        return JSONResponse(
            status_code=status_code,
            content={"code": exc.code, "message": exc.message, "details": exc.details},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_exception(request: Request, exc: Exception) -> JSONResponse:
        # Anything reaching here is a bug, not an expected domain
        # condition - log with full traceback at ERROR, and never leak
        # exception internals (file paths, library names, raw messages)
        # to the client; the response body for a 500 is intentionally
        # generic.
        logger.exception("Unhandled exception processing %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred. Please try again or contact support.",
                "details": {},
            },
        )
