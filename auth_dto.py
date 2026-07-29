from __future__ import annotations

from dataclasses import dataclass

from src.domain.entities import AnalyticsEventType


@dataclass(frozen=True, slots=True)
class DashboardSummaryRequestDTO:
    tenant_id: str
    agent_id: str | None = None
    days: int = 30


@dataclass(frozen=True, slots=True)
class DashboardSummaryDTO:
    total_conversations: int
    total_messages: int
    total_leads_captured: int
    total_leads_qualified: int
    total_escalations: int
    knowledge_query_miss_rate: float  # fraction of queries with no RAG hit
    fallback_model_usage_rate: float


@dataclass(frozen=True, slots=True)
class TimeSeriesRequestDTO:
    tenant_id: str
    event_type: AnalyticsEventType
    days: int = 30
    agent_id: str | None = None


@dataclass(frozen=True, slots=True)
class TimeSeriesPointDTO:
    date: str
    count: int
