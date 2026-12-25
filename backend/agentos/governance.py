"""Deterministic governance: roles, risk tiers and the decision for every tool call. The LLM never authorizes.

Rules:
- Blocked tools never run, for any role.
- Auditors can review plans and audit logs but never run tools.
- High-impact actions always wait for approval of the exact payload; no setting can disable this.
- Read and Write actions run once the user runs the previewed plan, which lists every step and its tier.
- Policy overrides can only raise a tool's tier, never lower it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import StrEnum

DEFAULT_APPROVAL_EXPIRY_MINUTES = 15

# Financial transactions are always blocked (PRD: the financial class never runs). AgentOS has no payment tools, but a
# goal that asks it to move money is refused before any model sees it, so the block never depends on the LLM obeying.
# Patterns match a direct instruction at the start of a sentence or clause ("Pay $50 to Sam", "...then transfer the
# funds"), not a mention ("email Alex asking them to pay the invoice").
_MONEY = r"(?:[$€£₹]\s?\d|\d[\d,.]*\s?(?:usd|dollars?|eur|euros?|gbp|pounds?|inr|rupees?|rs\b|btc|eth))"
_CLAUSE = r"(?:^|[.,;:!?\n]\s*|\b(?:and|then|also|please|now|pls)\s+)"
_RECIPIENT = r"(?:(?!(?:the|a|an|our|my|this|that)\b)[\w@.'-]+\s+)?"
FINANCIAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("payment", re.compile(_CLAUSE + r"(?:pay|send|wire|transfer|remit|deposit|withdraw)\s+" + _RECIPIENT + _MONEY,
                           re.IGNORECASE)),
    ("payment", re.compile(_CLAUSE + r"(?:pay|settle)\s+(?:the|this|that|my|our|their|an?)?\s*(?:invoice|bill)s?\b",
                           re.IGNORECASE)),
    ("funds transfer", re.compile(_CLAUSE + r"(?:transfer|wire|move|send)\s+(?:the\s+|my\s+|our\s+)?(?:money|funds|cash)\b",
                                  re.IGNORECASE)),
    ("payment", re.compile(_CLAUSE + r"(?:make|process|issue|initiate|send)\s+(?:a\s+|the\s+)?(?:payment|refund|wire)\b(?!\s+(?:reminders?|requests?|summar(?:y|ies)|reports?|updates?|status|details|links?|terms|plans?|notices?|confirmations?|schedules?)\b)",
                           re.IGNORECASE)),
    ("trade", re.compile(_CLAUSE + r"(?:buy|sell|purchase|trade|short)\s+(?:\d[\d,.]*\s+)?(?:[\w-]+\s+){0,2}?"
                         r"(?:shares?|stocks?|crypto|bitcoin|btc|eth|ether|options|bonds?)\b", re.IGNORECASE)),
    ("purchase", re.compile(_CLAUSE + r"(?:buy|purchase|order)\s+(?:[\w-]+\s+){0,4}?(?:for|at|worth)\s+" + _MONEY,
                            re.IGNORECASE)),
)
FINANCIAL_REFUSAL = ("AgentOS never makes payments, transfers, purchases or trades: financial actions are blocked by "
                     "policy. Remove that part of the goal and try again.")


def financial_action(text: str) -> str | None:
    """The kind of financial action the text directly asks for, or None. Deterministic; no model involved."""
    for kind, pattern in FINANCIAL_PATTERNS:
        if pattern.search(text):
            return kind
    return None


class Role(StrEnum):
    ADMIN = "admin"
    MEMBER = "member"
    AUDITOR = "auditor"

    @property
    def can_manage(self) -> bool:
        return self is Role.ADMIN

    @property
    def can_run_tools(self) -> bool:
        return self is not Role.AUDITOR


class RiskTier(StrEnum):
    READ = "read"
    WRITE = "write"
    HIGH_IMPACT = "high_impact"
    BLOCKED = "blocked"


TIER_RANK: dict[RiskTier, int] = {RiskTier.READ: 0, RiskTier.WRITE: 1, RiskTier.HIGH_IMPACT: 2, RiskTier.BLOCKED: 3}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    requires_approval: bool
    tier: RiskTier
    reason: str


@dataclass(frozen=True)
class Policy:
    overrides: tuple[tuple[str, RiskTier], ...] = ()
    approval_expiry_minutes: int = DEFAULT_APPROVAL_EXPIRY_MINUTES

    @classmethod
    def default(cls) -> Policy:
        return cls()

    def to_dict(self) -> dict[str, object]:
        return {"overrides": {tool: tier.value for tool, tier in self.overrides},
                "approval_expiry_minutes": self.approval_expiry_minutes}

    def with_override(self, tool: str, tier: RiskTier) -> Policy:
        kept = tuple((name, value) for name, value in self.overrides if name != tool)
        return replace(self, overrides=(*kept, (tool, tier)))

    def effective_tier(self, tool: str, default: RiskTier) -> RiskTier:
        override = dict(self.overrides).get(tool)
        if override is None or TIER_RANK[override] <= TIER_RANK[default]:
            return default
        return override

    def decide(self, role: Role, tool: str, default: RiskTier) -> Decision:
        tier = self.effective_tier(tool, default)
        if tier is RiskTier.BLOCKED:
            return Decision(False, False, tier, f"{tool} is blocked by policy.")
        if not role.can_run_tools:
            return Decision(False, False, tier, "Auditors can review plans and audit logs but cannot run tools.")
        if tier is RiskTier.HIGH_IMPACT:
            return Decision(True, True, tier, "High-impact action: waits for approval of the exact payload.")
        return Decision(True, False, tier, "Allowed once the previewed plan is run.")
