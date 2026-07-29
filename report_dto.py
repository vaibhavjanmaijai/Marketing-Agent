from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ContentType(str, Enum):
    SOCIAL_MEDIA_POST = "social_media_post"
    BLOG_POST = "blog_post"
    SEO_ARTICLE = "seo_article"
    MARKETING_CAMPAIGN_COPY = "marketing_campaign_copy"
    EMAIL_COPY = "email_copy"


@dataclass(frozen=True, slots=True)
class GenerateContentRequestDTO:
    tenant_id: str
    agent_slug: str
    content_type: ContentType
    topic: str
    target_audience: str = ""
    tone_override: str = ""
    max_length_words: int = 300


@dataclass(frozen=True, slots=True)
class GeneratedContentDTO:
    content_type: ContentType
    topic: str
    body: str
    model_used: str
    word_count: int
