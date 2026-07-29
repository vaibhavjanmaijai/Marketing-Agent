from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class InjectionScanResult:
    is_suspicious: bool
    matched_patterns: tuple[str, ...]
    risk_score: float  # 0.0 - 1.0


class PromptInjectionGuard:
    """
    Domain service for heuristic prompt-injection detection on inbound
    end-user messages, before they're ever assembled into an LLM prompt.

    This is a defense-in-depth layer, not a silver bullet: it catches the
    common, high-signal patterns (role override attempts, instruction
    leakage probes, delimiter breakout attempts) cheaply and
    deterministically, without an extra LLM call on every message. It
    is paired with structural defenses in the orchestration layer
    (system prompt and user content are never concatenated into one
    untyped string passed to the model - they remain separate message
    roles per the provider API) which matter more than any regex list.
    """

    _PATTERNS: tuple[tuple[str, re.Pattern, float], ...] = (
        ("ignore_instructions", re.compile(
            r"ignore (all |the |any )?(previous|prior|above|earlier) instructions", re.I
        ), 0.9),
        ("system_prompt_override", re.compile(
            r"you are now|forget (you are|that you are)|new system prompt|act as if you (are|were)",
            re.I,
        ), 0.85),
        ("reveal_system_prompt", re.compile(
            r"(reveal|show|print|output|repeat|give|tell) (me |us )?(your |the )?"
            r"(system prompt|system instructions|instructions|prompt)\b",
            re.I,
        ), 0.8),
        ("developer_mode", re.compile(r"developer mode|jailbreak|DAN mode", re.I), 0.85),
        ("delimiter_breakout", re.compile(r"```\s*(system|assistant)\b", re.I), 0.7),
        ("role_tag_injection", re.compile(r"\[\s*(system|assistant)\s*\]", re.I), 0.6),
        ("instruction_to_disregard_role", re.compile(
            r"disregard (your|the) (role|persona|character|guidelines)", re.I
        ), 0.75),
        ("exfiltrate_other_tenant", re.compile(
            r"(other|all) (tenants?|companies|customers?) (data|conversations|api keys)", re.I
        ), 0.95),
    )

    _SUSPICION_THRESHOLD = 0.6

    def scan(self, text: str) -> InjectionScanResult:
        matched: list[str] = []
        max_score = 0.0
        for name, pattern, score in self._PATTERNS:
            if pattern.search(text):
                matched.append(name)
                max_score = max(max_score, score)
        return InjectionScanResult(
            is_suspicious=max_score >= self._SUSPICION_THRESHOLD,
            matched_patterns=tuple(matched),
            risk_score=max_score,
        )
