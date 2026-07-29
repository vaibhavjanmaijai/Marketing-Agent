from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

from src.domain.exceptions import InvariantViolationError

_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}){1,2}$")


@dataclass(frozen=True, slots=True)
class BrandingConfig:
    """
    Per-tenant visual identity. Used by the admin dashboard and by any
    embeddable widget snippet the tenant puts on their own website.
    """

    display_name: str
    primary_color: str
    secondary_color: str
    logo_url: str | None = None
    favicon_url: str | None = None
    widget_greeting: str = "Hi! How can I help you today?"
    font_family: str = "Inter, system-ui, sans-serif"

    def __post_init__(self) -> None:
        if not self.display_name or not self.display_name.strip():
            raise InvariantViolationError("BrandingConfig.display_name cannot be empty.")
        for field_name, color in (
            ("primary_color", self.primary_color),
            ("secondary_color", self.secondary_color),
        ):
            if not _HEX_COLOR_RE.match(color):
                raise InvariantViolationError(
                    f"BrandingConfig.{field_name} must be a hex color, got: {color!r}"
                )


class AgentTone(str, Enum):
    PROFESSIONAL = "professional"
    FRIENDLY = "friendly"
    WARM = "warm"
    TECHNICAL = "technical"
    CASUAL = "casual"
    FORMAL = "formal"
    EMPATHETIC = "empathetic"


@dataclass(frozen=True, slots=True)
class AgentPersonality:
    """
    Defines who the agent *is*, independent of which LLM renders it.
    This is intentionally a value object (not free text baked into a
    prompt string) so the admin dashboard can edit individual fields
    and the prompt-assembly service can compose them deterministically.
    """

    name: str
    tones: tuple[AgentTone, ...]
    persona_description: str
    forbidden_topics: tuple[str, ...] = field(default_factory=tuple)
    escalation_instructions: str = ""
    language_style_notes: str = ""

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise InvariantViolationError("AgentPersonality.name cannot be empty.")
        if not self.tones:
            raise InvariantViolationError("AgentPersonality must define at least one tone.")
        if not self.persona_description.strip():
            raise InvariantViolationError("AgentPersonality.persona_description cannot be empty.")


class KnowledgeDomain(str, Enum):
    """High-level subject-matter tags used to scope RAG retrieval and FAQ matching."""

    CONSTRUCTION = "construction"
    ARCHITECTURE = "architecture"
    INTERIOR_DESIGN = "interior_design"
    CIVIL_ENGINEERING = "civil_engineering"
    BUILDING_MATERIALS = "building_materials"
    VENDOR_INFO = "vendor_info"
    COMPANY_SERVICES = "company_services"
    PRICING = "pricing"
    POLICIES = "policies"
    CITY_SERVICES = "city_services"

    RELATIONSHIP_EDUCATION = "relationship_education"
    MEMBERSHIP_PLANS = "membership_plans"
    SAFETY = "safety"
    LEGAL_INFO = "legal_info"
    PRIVACY = "privacy"
    FAQ = "faq"
    COMPANY_INFO = "company_info"

    GENERAL = "general"

    # Phase 2 — Apna Mestri specific domains
    LABOUR_MATCHING = "labour_matching"
    VENDOR_ONBOARDING = "vendor_onboarding"
    MARKETING_CONTENT = "marketing_content"
    LEAD_QUALIFICATION = "lead_qualification"
    ANALYTICS_INSIGHTS = "analytics_insights"
    BOOKING_SCHEDULING = "booking_scheduling"
    PROJECT_MANAGEMENT = "project_management"
    WORKER_PROFILES = "worker_profiles"
    MATERIAL_CATALOGUE = "material_catalogue"


class WorkerCategory(str, Enum):
    """Trade categories for Apna Mestri labour/contractor matching."""
    MASON = "mason"
    HELPER = "helper"
    CARPENTER = "carpenter"
    ELECTRICIAN = "electrician"
    PLUMBER = "plumber"
    PAINTER = "painter"
    FABRICATOR = "fabricator"
    ARCHITECT = "architect"
    CIVIL_ENGINEER = "civil_engineer"
    INTERIOR_DESIGNER = "interior_designer"
    CONTRACTOR = "contractor"
    TILER = "tiler"
    WATERPROOFING = "waterproofing"
    GLASS_WORKER = "glass_worker"
    ROOFER = "roofer"


class ContentPlatform(str, Enum):
    """Platforms the Marketing AI publishes/generates content for."""
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"
    LINKEDIN = "linkedin"
    X_TWITTER = "x_twitter"
    YOUTUBE = "youtube"
    GOOGLE_ADS = "google_ads"
    META_ADS = "meta_ads"
    EMAIL = "email"
    PUSH_NOTIFICATION = "push_notification"
    BLOG = "blog"
    SEO_ARTICLE = "seo_article"
    WHATSAPP_BROADCAST = "whatsapp_broadcast"


class ContentType(str, Enum):
    POST = "post"
    REEL_SCRIPT = "reel_script"
    AD_COPY = "ad_copy"
    BLOG_POST = "blog_post"
    SEO_ARTICLE = "seo_article"
    EMAIL_CAMPAIGN = "email_campaign"
    PUSH_NOTIFICATION = "push_notification"
    CAPTION = "caption"
    HASHTAG_SET = "hashtag_set"
    VIDEO_SCRIPT = "video_script"


class VendorCategory(str, Enum):
    MATERIALS_SUPPLIER = "materials_supplier"
    EQUIPMENT_RENTAL = "equipment_rental"
    TOOLS_SUPPLIER = "tools_supplier"
    SAFETY_EQUIPMENT = "safety_equipment"
    CEMENT_AGGREGATE = "cement_aggregate"
    STEEL_IRON = "steel_iron"
    TILES_FLOORING = "tiles_flooring"
    PAINT_CHEMICALS = "paint_chemicals"
    ELECTRICAL_MATERIALS = "electrical_materials"
    PLUMBING_MATERIALS = "plumbing_materials"
    WOOD_TIMBER = "wood_timber"
    GLASS_ALUMINIUM = "glass_aluminium"
    READY_MIX_CONCRETE = "ready_mix_concrete"
    INTERIOR_MATERIALS = "interior_materials"
