"""
Base domain exceptions.

All domain-level errors inherit from DomainException. This lets the
presentation layer catch DomainException once at the FastAPI exception
handler level and map every domain error to an appropriate HTTP status,
without the domain layer knowing anything about HTTP.
"""
from __future__ import annotations


class DomainException(Exception):
    """Base class for all domain-layer exceptions."""

    #: Default error code exposed to API consumers. Subclasses should override.
    code: str = "DOMAIN_ERROR"

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return f"{self.__class__.__name__}(code={self.code!r}, message={self.message!r})"


class EntityNotFoundError(DomainException):
    code = "ENTITY_NOT_FOUND"

    def __init__(self, entity_name: str, identifier: str) -> None:
        super().__init__(
            f"{entity_name} with id '{identifier}' was not found.",
            details={"entity": entity_name, "id": identifier},
        )
        self.entity_name = entity_name
        self.identifier = identifier


class EntityAlreadyExistsError(DomainException):
    code = "ENTITY_ALREADY_EXISTS"

    def __init__(self, entity_name: str, identifier: str) -> None:
        super().__init__(
            f"{entity_name} with identifier '{identifier}' already exists.",
            details={"entity": entity_name, "id": identifier},
        )


class InvariantViolationError(DomainException):
    """Raised when an entity or value object's invariants would be broken."""

    code = "INVARIANT_VIOLATION"


class TenantIsolationViolationError(DomainException):
    """
    Raised when code attempts to access or mutate a resource that does not
    belong to the currently active tenant context.

    This is a hard stop. There is no recoverable path for this exception -
    it indicates either a programming bug or an attempted cross-tenant
    data access, both of which must fail loudly rather than silently
    filtering data.
    """

    code = "TENANT_ISOLATION_VIOLATION"

    def __init__(self, expected_tenant_id: str, actual_tenant_id: str | None, resource: str) -> None:
        super().__init__(
            f"Cross-tenant access blocked on resource '{resource}': "
            f"expected tenant '{expected_tenant_id}', resource belongs to "
            f"'{actual_tenant_id}'.",
            details={
                "expected_tenant_id": expected_tenant_id,
                "actual_tenant_id": actual_tenant_id,
                "resource": resource,
            },
        )


class QuotaExceededError(DomainException):
    code = "QUOTA_EXCEEDED"

    def __init__(self, quota_name: str, limit: int, current: int) -> None:
        super().__init__(
            f"Quota '{quota_name}' exceeded: {current}/{limit}.",
            details={"quota": quota_name, "limit": limit, "current": current},
        )


class InvalidStateTransitionError(DomainException):
    code = "INVALID_STATE_TRANSITION"

    def __init__(self, entity_name: str, from_state: str, to_state: str) -> None:
        super().__init__(
            f"{entity_name} cannot transition from '{from_state}' to '{to_state}'.",
            details={"entity": entity_name, "from": from_state, "to": to_state},
        )


class AuthenticationError(DomainException):
    code = "AUTHENTICATION_FAILED"


class AuthorizationError(DomainException):
    code = "AUTHORIZATION_FAILED"

    def __init__(self, action: str, resource: str) -> None:
        super().__init__(
            f"Not authorized to perform '{action}' on '{resource}'.",
            details={"action": action, "resource": resource},
        )


class PromptInjectionDetectedError(DomainException):
    """
    Raised by the domain's input sanitization service when a message is
    flagged as a likely prompt-injection attempt against the agent's
    system prompt or tool-use boundaries.
    """

    code = "PROMPT_INJECTION_DETECTED"
