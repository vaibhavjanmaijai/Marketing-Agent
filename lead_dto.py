from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ReportPeriod(str, Enum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


@dataclass(frozen=True, slots=True)
class GenerateReportRequestDTO:
    tenant_id: str
    agent_id: str | None
    period: ReportPeriod


@dataclass(frozen=True, slots=True)
class ReportDTO:
    tenant_id: str
    period: ReportPeriod
    generated_at: str
    summary: dict
    top_leads: list[dict] = field(default_factory=list)
    narrative: str = ""
