from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from src.application.dto.marketing_dto import (
    BulkGenerateCampaignRequestDTO,
    GenerateMarketingContentRequestDTO,
    GetContentCalendarRequestDTO,
    ScheduleContentRequestDTO,
)
from src.application.use_cases.marketing.marketing_use_cases import (
    BulkGenerateCampaignUseCase,
    GenerateMarketingContentUseCase,
    GetContentCalendarUseCase,
    ScheduleContentUseCase,
)
from src.domain.entities import User
from src.presentation.api.v1.dependencies.container import get_llm_provider_factory
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.tenant_scope import require_tenant_scoped_user

router = APIRouter(prefix="/marketing", tags=["Agent 1 — Marketing AI"])


# ---- Request / Response Schemas ----

class GenerateContentRequest(BaseModel):
    agent_slug: str = Field(default="apna-mestri-marketing")
    platform: str = Field(..., examples=["instagram", "facebook", "google_ads"])
    content_type: str = Field(..., examples=["post", "ad_copy", "reel_script"])
    topic: str = Field(..., min_length=3)
    target_audience: str = Field(default="construction customers in Hyderabad")
    campaign_name: str = Field(default="")
    festival_or_season: str | None = None
    tone_override: str = Field(default="")
    include_hashtags: bool = True
    include_cta: bool = True
    max_length_words: int = Field(default=300, ge=50, le=3000)
    seo_keywords: list[str] = Field(default_factory=list)


class BulkCampaignRequest(BaseModel):
    agent_slug: str = Field(default="apna-mestri-marketing")
    campaign_name: str = Field(..., min_length=1)
    topic: str = Field(..., min_length=3)
    target_audience: str = Field(default="construction customers in Hyderabad")
    platforms: list[str] = Field(
        default=["instagram", "facebook", "whatsapp_broadcast"],
        description="List of platform values to generate content for",
    )
    festival_or_season: str | None = None
    tone_override: str = Field(default="")


class ScheduleContentRequest(BaseModel):
    content_id: str
    scheduled_at: datetime


# ---- Endpoints ----

@router.post("/content/generate", summary="Generate marketing content for one platform")
async def generate_content(
    payload: GenerateContentRequest,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
):
    """
    Generates a single piece of marketing content. The Marketing AI uses
    brand context, platform constraints, and your topic/tone to produce
    platform-native copy with headline, body, hashtags, CTA, and an
    image generation prompt.

    Supported platforms: instagram, facebook, linkedin, x_twitter,
    google_ads, meta_ads, email, push_notification, blog,
    seo_article, whatsapp_broadcast.
    """
    from src.infrastructure.persistence.in_memory.phase2_repositories import InMemoryContentPieceRepository
    # In production this is wired to SqlAlchemyContentPieceRepository
    # For now we use a request-scoped instance (will be replaced when
    # the Postgres adapter is written as part of the migration step)
    content_repo = InMemoryContentPieceRepository()

    use_case = GenerateMarketingContentUseCase(
        content_repo=content_repo,
        agent_repo=repos.agent_repo,
        analytics_repo=repos.analytics_repo,
        llm_factory=get_llm_provider_factory(),
    )
    result = await use_case.execute(GenerateMarketingContentRequestDTO(
        tenant_id=current_user.tenant_id.value,
        agent_slug=payload.agent_slug,
        platform=payload.platform,
        content_type=payload.content_type,
        topic=payload.topic,
        target_audience=payload.target_audience,
        campaign_name=payload.campaign_name,
        festival_or_season=payload.festival_or_season,
        tone_override=payload.tone_override,
        include_hashtags=payload.include_hashtags,
        include_cta=payload.include_cta,
        max_length_words=payload.max_length_words,
        seo_keywords=payload.seo_keywords,
    ))
    return result


@router.post("/content/bulk-campaign", summary="Generate a full campaign across multiple platforms")
async def bulk_campaign(
    payload: BulkCampaignRequest,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
):
    """
    Generates content for an entire campaign across all requested platforms
    in a single call. Perfect for festival campaigns (Diwali, Ugadi,
    Sankranti), seasonal pushes (monsoon waterproofing, summer painting),
    or new service launches.
    """
    from src.infrastructure.persistence.in_memory.phase2_repositories import InMemoryContentPieceRepository
    content_repo = InMemoryContentPieceRepository()

    generate_uc = GenerateMarketingContentUseCase(
        content_repo=content_repo,
        agent_repo=repos.agent_repo,
        analytics_repo=repos.analytics_repo,
        llm_factory=get_llm_provider_factory(),
    )
    bulk_uc = BulkGenerateCampaignUseCase(generate_uc)
    result = await bulk_uc.execute(BulkGenerateCampaignRequestDTO(
        tenant_id=current_user.tenant_id.value,
        agent_slug=payload.agent_slug,
        campaign_name=payload.campaign_name,
        topic=payload.topic,
        target_audience=payload.target_audience,
        platforms=payload.platforms,
        festival_or_season=payload.festival_or_season,
        tone_override=payload.tone_override,
    ))
    return result


@router.post("/content/{content_id}/schedule", summary="Schedule content for publishing")
async def schedule_content(
    content_id: str,
    payload: ScheduleContentRequest,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
):
    from src.infrastructure.persistence.in_memory.phase2_repositories import InMemoryContentPieceRepository
    content_repo = InMemoryContentPieceRepository()
    use_case = ScheduleContentUseCase(content_repo)
    result = await use_case.execute(
        ScheduleContentRequestDTO(content_id=content_id, scheduled_at=payload.scheduled_at),
        acting_tenant_id=current_user.tenant_id.value,
    )
    return result


@router.get("/content/calendar", summary="Get the content calendar")
async def get_content_calendar(
    campaign_name: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
):
    """Returns the content calendar with optional filtering by platform, campaign, and status."""
    from src.infrastructure.persistence.in_memory.phase2_repositories import InMemoryContentPieceRepository
    content_repo = InMemoryContentPieceRepository()
    use_case = GetContentCalendarUseCase(content_repo)
    result = await use_case.execute(GetContentCalendarRequestDTO(
        tenant_id=current_user.tenant_id.value,
        campaign_name=campaign_name,
        platform=platform,
        status=status,
        limit=limit,
        offset=offset,
    ))
    return result


@router.get("/platforms", summary="List supported content platforms")
async def list_platforms():
    """Returns all content platforms and their constraints."""
    from src.application.use_cases.marketing.marketing_use_cases import _PLATFORM_CONSTRAINTS
    from src.domain.value_objects import ContentPlatform, ContentType
    return {
        "platforms": [p.value for p in ContentPlatform],
        "content_types": [c.value for c in ContentType],
        "platform_constraints": _PLATFORM_CONSTRAINTS,
    }


@router.get("/campaign-templates", summary="Get pre-built campaign templates for Apna Mestri")
async def get_campaign_templates():
    """Returns pre-built campaign templates for common Apna Mestri campaigns."""
    from agents.apna_mestri.marketing.agent_config import CAMPAIGN_TEMPLATES
    return {"templates": CAMPAIGN_TEMPLATES}
