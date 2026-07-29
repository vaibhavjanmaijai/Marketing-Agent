from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from enum import Enum

from src.domain.exceptions import InvariantViolationError

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True, slots=True)
class Email:
    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or not _EMAIL_RE.match(self.value):
            raise InvariantViolationError(f"Invalid email address: {self.value!r}")
        object.__setattr__(self, "value", self.value.strip().lower())

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class PhoneNumber:
    """E.164-ish phone number, required for WhatsApp integration."""

    value: str

    def __post_init__(self) -> None:
        cleaned = re.sub(r"[\s\-()]", "", self.value)
        if not re.match(r"^\+?[1-9]\d{7,14}$", cleaned):
            raise InvariantViolationError(f"Invalid phone number: {self.value!r}")
        if not cleaned.startswith("+"):
            cleaned = "+" + cleaned
        object.__setattr__(self, "value", cleaned)

    def __str__(self) -> str:
        return self.value


class ModelProvider(str, Enum):
    """
    Supported LLM providers. Switching a tenant or agent between providers
    is a configuration change (this enum value + a model name string),
    never a code change - see LLMProviderFactory in the infrastructure layer.
    """

    CLAUDE = "claude"
    OPENAI = "openai"
    GEMINI = "gemini"


class UserRole(str, Enum):
    SUPER_ADMIN = "super_admin"          # Platform-level, cross-tenant
    TENANT_ADMIN = "tenant_admin"        # Full control within one tenant
    TENANT_MANAGER = "tenant_manager"    # Manage agents/content, no billing/users
    TENANT_AGENT_OPERATOR = "tenant_operator"  # Day-to-day: leads, conversations
    TENANT_VIEWER = "tenant_viewer"      # Read-only analytics/dashboards


class ConversationChannel(str, Enum):
    WEB_WIDGET = "web_widget"
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    API = "api"


@dataclass(frozen=True, slots=True)
class PlainApiKey:
    """
    The plaintext API key, shown to the user exactly once at creation time.
    Never persisted in this form - see ApiKeyHash.
    """

    value: str
    prefix: str  # first 8 chars, safe to log/display for identification

    @staticmethod
    def generate(env_prefix: str = "sk_live") -> "PlainApiKey":
        token = secrets.token_urlsafe(32)
        full = f"{env_prefix}_{token}"
        return PlainApiKey(value=full, prefix=full[: len(env_prefix) + 9])

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class ApiKeyHash:
    """SHA-256 hash of an API key, the only form ever stored in the database."""

    value: str

    @staticmethod
    def from_plain(plain: PlainApiKey) -> "ApiKeyHash":
        digest = hashlib.sha256(plain.value.encode("utf-8")).hexdigest()
        return ApiKeyHash(value=digest)

    @staticmethod
    def from_raw_string(raw: str) -> "ApiKeyHash":
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        return ApiKeyHash(value=digest)

    def __str__(self) -> str:
        return self.value
