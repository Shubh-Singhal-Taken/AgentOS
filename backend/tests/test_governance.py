"""Role and risk-tier decisions. High-impact always needs approval; Blocked and Auditor never run tools."""
import pytest

from agentos.governance import Policy, RiskTier, Role


@pytest.fixture()
def policy() -> Policy:
    return Policy.default()


@pytest.mark.parametrize("role", [Role.ADMIN, Role.MEMBER])
def test_read_and_write_tiers_run_without_extra_approval(policy: Policy, role: Role) -> None:
    for tier in (RiskTier.READ, RiskTier.WRITE):
        decision = policy.decide(role, "files.read", tier)
        assert decision.allowed is True
        assert decision.requires_approval is False


@pytest.mark.parametrize("role", [Role.ADMIN, Role.MEMBER])
def test_high_impact_always_requires_approval(policy: Policy, role: Role) -> None:
    decision = policy.decide(role, "gmail.send", RiskTier.HIGH_IMPACT)

    assert decision.allowed is True
    assert decision.requires_approval is True
    assert decision.tier is RiskTier.HIGH_IMPACT


def test_auditor_cannot_run_any_tool(policy: Policy) -> None:
    decision = policy.decide(Role.AUDITOR, "files.search", RiskTier.READ)

    assert decision.allowed is False
    assert "Auditor" in decision.reason


def test_blocked_tier_is_denied_for_admins_too(policy: Policy) -> None:
    decision = policy.decide(Role.ADMIN, "payments.transfer", RiskTier.BLOCKED)

    assert decision.allowed is False


def test_override_can_raise_a_tier(policy: Policy) -> None:
    raised = policy.with_override("files.move", RiskTier.HIGH_IMPACT)

    decision = raised.decide(Role.MEMBER, "files.move", RiskTier.WRITE)

    assert decision.tier is RiskTier.HIGH_IMPACT
    assert decision.requires_approval is True


def test_override_can_never_lower_a_high_impact_tool(policy: Policy) -> None:
    lowered = policy.with_override("gmail.send", RiskTier.READ)

    decision = lowered.decide(Role.ADMIN, "gmail.send", RiskTier.HIGH_IMPACT)

    assert decision.tier is RiskTier.HIGH_IMPACT
    assert decision.requires_approval is True


def test_with_override_returns_a_new_policy(policy: Policy) -> None:
    changed = policy.with_override("files.move", RiskTier.HIGH_IMPACT)

    assert policy.effective_tier("files.move", RiskTier.WRITE) is RiskTier.WRITE
    assert changed is not policy


def test_only_admins_manage_policy_and_profiles() -> None:
    assert Role.ADMIN.can_manage is True
    assert Role.MEMBER.can_manage is False
    assert Role.AUDITOR.can_manage is False
