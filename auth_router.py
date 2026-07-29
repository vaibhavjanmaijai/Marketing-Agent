from __future__ import annotations

from fastapi import APIRouter, Depends

from src.application.dto.content_dto import GenerateContentRequestDTO
from src.application.dto.messaging_automation_dto import (
    SendFollowUpEmailRequestDTO,
    SendWhatsAppFollowUpRequestDTO,
)
from src.application.use_cases.content.content_use_cases import GenerateContentUseCase
from src.application.use_cases.email.email_use_cases import SendFollowUpEmailUseCase
from src.application.use_cases.whatsapp.whatsapp_use_cases import SendWhatsAppFollowUpUseCase
from src.domain.entities import User
from src.presentation.api.schemas import (
    GeneratedContentResponseSchema,
    GenerateContentRequestSchema,
    SendEmailResponseSchema,
    SendFollowUpEmailRequestSchema,
    SendWhatsAppFollowUpRequestSchema,
    SendWhatsAppResponseSchema,
)
from src.presentation.api.v1.dependencies.container import (
    get_email_sender,
    get_llm_provider_factory,
    get_whatsapp_sender,
)
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.tenant_scope import require_tenant_scoped_user

router = APIRouter(tags=["Content & Outreach"])


@router.post("/content", response_model=GeneratedContentResponseSchema, summary="Generate marketing/content copy")
async def generate_content(
    payload: GenerateContentRequestSchema,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> GeneratedContentResponseSchema:
    use_case = GenerateContentUseCase(repos.agent_repo, get_llm_provider_factory(), repos.analytics_repo)
    result = await use_case.execute(
        GenerateContentRequestDTO(
            tenant_id=current_user.tenant_id.value, agent_slug=payload.agent_slug,
            content_type=payload.content_type, topic=payload.topic,
            target_audience=payload.target_audience, tone_override=payload.tone_override,
            max_length_words=payload.max_length_words,
        ),
        acting_user=current_user,
    )
    return GeneratedContentResponseSchema(**result.__dict__)


@router.post("/email", response_model=SendEmailResponseSchema, summary="Send a templated follow-up email to a lead")
async def send_email(
    payload: SendFollowUpEmailRequestSchema,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> SendEmailResponseSchema:
    use_case = SendFollowUpEmailUseCase(repos.lead_repo, repos.agent_repo, get_email_sender(), repos.analytics_repo)
    result = await use_case.execute(
        SendFollowUpEmailRequestDTO(
            tenant_id=current_user.tenant_id.value, agent_slug=payload.agent_slug, lead_id=payload.lead_id,
            template=payload.template, custom_subject=payload.custom_subject, custom_body=payload.custom_body,
        ),
        acting_user=current_user,
    )
    return SendEmailResponseSchema(**result.__dict__)


@router.post("/whatsapp", response_model=SendWhatsAppResponseSchema, summary="Send a templated WhatsApp follow-up to a lead")
async def send_whatsapp(
    payload: SendWhatsAppFollowUpRequestSchema,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
) -> SendWhatsAppResponseSchema:
    use_case = SendWhatsAppFollowUpUseCase(repos.lead_repo, repos.agent_repo, get_whatsapp_sender(), repos.analytics_repo)
    result = await use_case.execute(
        SendWhatsAppFollowUpRequestDTO(
            tenant_id=current_user.tenant_id.value, agent_slug=payload.agent_slug, lead_id=payload.lead_id,
            template=payload.template, custom_body=payload.custom_body, template_params=payload.template_params,
        ),
        acting_user=current_user,
    )
    return SendWhatsAppResponseSchema(**result.__dict__)
