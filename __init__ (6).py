"""
Identifier value objects.

Using dedicated, immutable types for IDs (rather than bare `str` or `UUID`)
prevents an entire class of bugs where a UserId is accidentally passed where
a TenantId was expected - the type checker catches it at the call site
instead of it surfacing as a cross-tenant data leak at runtime.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from src.domain.exceptions import InvariantViolationError

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)


def _validate_uuid(value: str, type_name: str) -> str:
    if not isinstance(value, str) or not _UUID_RE.match(value):
        raise InvariantViolationError(f"{type_name} must be a valid UUID string, got: {value!r}")
    return value.lower()


@dataclass(frozen=True, slots=True)
class TenantId:
    """
    Uniquely identifies a tenant (a company using the platform).

    This is the single most important identifier in the whole system -
    it is the value every RLS policy filters on and every repository
    method requires. Treat its presence as non-negotiable.
    """

    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "TenantId")

    @staticmethod
    def generate() -> "TenantId":
        return TenantId(str(uuid.uuid4()))

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class UserId:
    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "UserId")

    @staticmethod
    def generate() -> "UserId":
        return UserId(str(uuid.uuid4()))

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class ConversationId:
    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "ConversationId")

    @staticmethod
    def generate() -> "ConversationId":
        return ConversationId(str(uuid.uuid4()))

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class AgentId:
    """Identifies a configured AI agent (e.g. the Apna Mestri agent) within a tenant."""

    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "AgentId")

    @staticmethod
    def generate() -> "AgentId":
        return AgentId(str(uuid.uuid4()))

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class LeadId:
    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "LeadId")

    @staticmethod
    def generate() -> "LeadId":
        return LeadId(str(uuid.uuid4()))

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class DocumentId:
    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "DocumentId")

    @staticmethod
    def generate() -> "DocumentId":
        return DocumentId(str(uuid.uuid4()))

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class WorkerId:
    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "WorkerId")

    @staticmethod
    def generate() -> "WorkerId":
        return WorkerId(str(uuid.uuid4()))

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class VendorId:
    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "VendorId")

    @staticmethod
    def generate() -> "VendorId":
        return VendorId(str(uuid.uuid4()))

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class ContentPieceId:
    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "ContentPieceId")

    @staticmethod
    def generate() -> "ContentPieceId":
        return ContentPieceId(str(uuid.uuid4()))

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class BookingId:
    value: str

    def __post_init__(self) -> None:
        _validate_uuid(self.value, "BookingId")

    @staticmethod
    def generate() -> "BookingId":
        return BookingId(str(uuid.uuid4()))

    def __str__(self) -> str:
        return self.value
