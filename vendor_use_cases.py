"""
Agent 5 — Lead Qualification AI use cases.

Analyzes incoming leads, assigns confidence scores, detects spam,
prioritizes high-value customers, and routes leads to the correct team.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

from src.application.interfaces import LLMProviderFactory, LLMRequest, ChatTurn, ChatRole
from src.domain.entities.lead import Lead, LeadStatus, LeadSource
from src.domain.exceptions import EntityNotFoundError
from src.domain.repositories import AgentRepository, AnalyticsRepository, LeadRepository
from src.domain.value_objects import TenantId
from src.domain.value_objects.identifiers import LeadId

logger = logging.getLogger(__name__)

_QUALIFICATION_PROMPT = """You are a lead qualification AI for Apna Mestri, a construction marketplace in Hyderabad.

Analyze this incoming lead and provide a qualification assessment.

Lead data:
Contact name: {contact_name}
Contact phone: {contact_phone}
Contact email: {contact_email}
Source: {source}
Message/Notes: {notes}
Qualification data: {qualification_data}

Assess:
1. Is this likely a genuine customer or spam/bot?
2. How valuable is this lead (high-value = large project, clear intent, good contact info)?
3. Which team should handle this?
4. What is the confidence score (0.0 to 1.0) that this lead will convert?

Teams: sales, support, vendor_team, architect_team, spam

Return ONLY valid JSON:
{{
  "is_spam": false,
  "confidence_score": 0.75,
  "priority": "high",
  "assigned_team": "sales",
  "reasoning": "Clear project intent, specific location, valid phone",
  "suggested_next_action": "Call within 2 hours to discuss project",
  "estimated_project_value": "medium",
  "disqualification_reason": null
}}"""


@dataclass(frozen=True, slots=True)
class QualifyLeadRequestDTO:
    tenant_id: str
    lead_id: str
    agent_slug: str = "apna-mestri-lead-qualification"
    force_requalifly: bool = False


@dataclass(frozen=True, slots=True)
class LeadQualificationResultDTO:
    lead_id: str
    is_spam: bool
    confidence_score: float
    priority: str
    assigned_team: str
    reasoning: str
    suggested_next_action: str
    estimated_project_value: str
    disqualification_reason: str | None
    new_status: str


@dataclass(frozen=True, slots=True)
class BulkQualifyRequestDTO:
    tenant_id: str
    agent_slug: str = "apna-mestri-lead-qualification"
    status_filter: str = "new"
    limit: int = 20


class QualifyLeadUseCase:
    """
    Uses AI to score, classify, and route a single lead.
    Updates the lead's status and stores qualification metadata.
    """

    def __init__(
        self,
        lead_repo: LeadRepository,
        agent_repo: AgentRepository,
        llm_factory: LLMProviderFactory,
    ) -> None:
        self._lead_repo = lead_repo
        self._agent_repo = agent_repo
        self._llm_factory = llm_factory

    async def execute(self, req: QualifyLeadRequestDTO) -> LeadQualificationResultDTO:
        tenant_id = TenantId(req.tenant_id)
        lead = await self._lead_repo.get_by_id(LeadId(req.lead_id), tenant_id)
        if lead is None:
            raise EntityNotFoundError("Lead", req.lead_id)

        agent = await self._agent_repo.get_by_slug(req.agent_slug, tenant_id)
        if agent is None:
            raise EntityNotFoundError("Agent", req.agent_slug)

        notes = lead.qualification_data.get("notes", "")
        prompt = _QUALIFICATION_PROMPT.format(
            contact_name=lead.contact_name or "Unknown",
            contact_phone=lead.contact_phone or "Not provided",
            contact_email=lead.contact_email or "Not provided",
            source=lead.source.value,
            notes=notes,
            qualification_data=json.dumps(lead.qualification_data),
        )

        provider = self._llm_factory.get_provider(agent.model_config_.provider)
        result = await provider.complete(LLMRequest(
            system_prompt="You are a precise lead qualification system. Return only valid JSON.",
            messages=(ChatTurn(role=ChatRole.USER, content=prompt),),
            model_name=agent.model_config_.model_name,
            temperature=0.1,
            max_output_tokens=400,
        ))

        try:
            raw = result.content.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1].lstrip("json").strip()
            parsed = json.loads(raw)
        except (json.JSONDecodeError, IndexError):
            parsed = {
                "is_spam": False, "confidence_score": 0.5, "priority": "medium",
                "assigned_team": "sales", "reasoning": "AI parsing failed - manual review needed",
                "suggested_next_action": "Manual review", "estimated_project_value": "unknown",
                "disqualification_reason": None,
            }

        is_spam = bool(parsed.get("is_spam", False))
        confidence = float(parsed.get("confidence_score", 0.5))
        priority = parsed.get("priority", "medium")
        assigned_team = parsed.get("assigned_team", "sales")

        # Update lead status respecting the state machine:
        # NEW → QUALIFYING → QUALIFIED (two steps required for QUALIFIED)
        # NEW → QUALIFYING → DISQUALIFIED
        if is_spam:
            if lead.status == LeadStatus.NEW:
                lead.transition_to(LeadStatus.QUALIFYING)
            lead.transition_to(LeadStatus.DISQUALIFIED)
        elif confidence >= 0.7:
            if lead.status == LeadStatus.NEW:
                lead.transition_to(LeadStatus.QUALIFYING)
            lead.transition_to(LeadStatus.QUALIFIED)
        else:
            if lead.status == LeadStatus.NEW:
                lead.transition_to(LeadStatus.QUALIFYING)

        # Store qualification metadata
        lead.qualification_data.update({
            "ai_confidence_score": confidence,
            "ai_priority": priority,
            "ai_assigned_team": assigned_team,
            "ai_is_spam": is_spam,
            "ai_reasoning": parsed.get("reasoning", ""),
            "ai_suggested_next_action": parsed.get("suggested_next_action", ""),
            "ai_estimated_project_value": parsed.get("estimated_project_value", "unknown"),
        })
        await self._lead_repo.save(lead)

        return LeadQualificationResultDTO(
            lead_id=req.lead_id,
            is_spam=is_spam,
            confidence_score=confidence,
            priority=priority,
            assigned_team=assigned_team,
            reasoning=parsed.get("reasoning", ""),
            suggested_next_action=parsed.get("suggested_next_action", ""),
            estimated_project_value=parsed.get("estimated_project_value", "unknown"),
            disqualification_reason=parsed.get("disqualification_reason"),
            new_status=lead.status.value,
        )


class BulkQualifyLeadsUseCase:
    """Qualifies multiple new leads in one pass."""

    def __init__(self, qualify_uc: QualifyLeadUseCase, lead_repo: LeadRepository) -> None:
        self._qualify = qualify_uc
        self._lead_repo = lead_repo

    async def execute(self, req: BulkQualifyRequestDTO) -> list[LeadQualificationResultDTO]:
        tenant_id = TenantId(req.tenant_id)
        status = LeadStatus(req.status_filter) if req.status_filter else LeadStatus.NEW
        leads = await self._lead_repo.list_by_tenant(
            tenant_id, status=status, limit=req.limit
        )
        results = []
        for lead in leads:
            try:
                r = await self._qualify.execute(QualifyLeadRequestDTO(
                    tenant_id=req.tenant_id,
                    lead_id=lead.id.value,
                    agent_slug=req.agent_slug,
                ))
                results.append(r)
            except Exception as exc:
                logger.warning("Failed to qualify lead %s: %s", lead.id, exc)
        return results
