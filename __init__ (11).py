from __future__ import annotations

from src.application.dto.content_dto import GeneratedContentDTO, GenerateContentRequestDTO
from src.application.interfaces import ChatRole, ChatTurn, LLMProviderFactory, LLMRequest
from src.domain.entities import AnalyticsEvent, AnalyticsEventType, User
from src.domain.exceptions import EntityNotFoundError
from src.domain.repositories import AgentRepository, AnalyticsRepository
from src.domain.value_objects import TenantId

_CONTENT_TYPE_INSTRUCTIONS = {
    "social_media_post": (
        "Write a short, engaging social media post (Instagram/Facebook style). "
        "Use 1-2 relevant hashtags. Keep it punchy."
    ),
    "blog_post": "Write a complete, well-structured blog post with a clear introduction, body, and conclusion.",
    "seo_article": (
        "Write an SEO-optimized article. Naturally include the topic keyword several times. "
        "Use a clear H1-style opening line and short paragraphs."
    ),
    "marketing_campaign_copy": "Write persuasive marketing campaign copy with a clear call to action.",
    "email_copy": "Write the body of a marketing email, with a compelling subject-line suggestion at the top.",
}


class GenerateContentUseCase:
    """
    Generates marketing/content assets (social posts, blog/SEO articles,
    campaign copy, email copy) using the SAME agent identity (personality
    + brand voice) that powers that tenant's chat agent - this is
    deliberate: Apna Mestri's blog posts should sound like Apna Mestri,
    not like a generic content-writer persona, which is why this use case
    reuses the agent's configured model/tone rather than hardcoding a
    separate "content agent" prompt.
    """

    def __init__(
        self,
        agent_repo: AgentRepository,
        llm_factory: LLMProviderFactory,
        analytics_repo: AnalyticsRepository,
    ) -> None:
        self._agents = agent_repo
        self._llm_factory = llm_factory
        self._analytics = analytics_repo

    async def execute(self, request: GenerateContentRequestDTO, acting_user: User) -> GeneratedContentDTO:
        acting_user.require("agent.configure", "content")  # reuse existing manage-content-capable roles
        tenant_id = TenantId(request.tenant_id)
        if not acting_user.belongs_to_tenant(tenant_id):
            from src.domain.exceptions import TenantIsolationViolationError

            raise TenantIsolationViolationError(str(acting_user.tenant_id), request.tenant_id, "content")

        agent = await self._agents.get_by_slug(request.agent_slug, tenant_id)
        if agent is None:
            raise EntityNotFoundError("Agent", request.agent_slug)

        instructions = _CONTENT_TYPE_INSTRUCTIONS[request.content_type.value]
        tone = request.tone_override or ", ".join(t.value for t in agent.personality.tones)

        system_prompt = (
            f"You are a content writer for {agent.personality.name}, "
            f"{agent.personality.persona_description}\n\n"
            f"Task: {instructions}\n"
            f"Tone: {tone}.\n"
            f"Maximum length: approximately {request.max_length_words} words.\n"
            "Write only the content itself - no preamble, no explanation of what you wrote."
        )
        user_prompt = f"Topic: {request.topic}"
        if request.target_audience:
            user_prompt += f"\nTarget audience: {request.target_audience}"

        model_cfg = agent.model_config_
        provider = self._llm_factory.get_provider(model_cfg.provider)
        result = await provider.complete(LLMRequest(
            system_prompt=system_prompt,
            messages=(ChatTurn(role=ChatRole.USER, content=user_prompt),),
            model_name=model_cfg.model_name,
            temperature=max(model_cfg.temperature, 0.6),  # content benefits from more creative variance
            max_output_tokens=min(model_cfg.max_output_tokens, request.max_length_words * 3),
        ))

        await self._analytics.record(
            AnalyticsEvent.create(
                tenant_id, AnalyticsEventType.CONTENT_GENERATED, agent_id=agent.id,
                properties={"content_type": request.content_type.value, "topic": request.topic},
            )
        )

        return GeneratedContentDTO(
            content_type=request.content_type,
            topic=request.topic,
            body=result.content,
            model_used=result.model_used,
            word_count=len(result.content.split()),
        )
