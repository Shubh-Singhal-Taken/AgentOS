"""Deterministic governance: roles, risk tiers and the decision for every tool call. The LLM never authorizes.

Rules:
- Blocked tools never run, for any role.
- Auditors can review plans and audit logs but never run tools.
- High-impact actions always wait for approval of the exact payload; no setting can disable this.
- Read and Write actions run once the user runs the previewed plan, which lists every step and its tier.
- Policy overrides can only raise a tool's tier, never lower it.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

DEFAULT_APPROVAL_EXPIRY_MINUTES = 15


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
