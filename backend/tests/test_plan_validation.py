"""Plan validation: the gate between the LLM's draft and anything that can run."""
from typing import Any

import pytest

from agentos.catalog import default_catalog
from agentos.governance import Policy, RiskTier, Role
from agentos.orchestration.plan import MAX_STEPS, PlanDraft, PlanStepDraft, validate_plan

ATTENDEES = ["alex@example.com", "sam@example.com"]


def step(key: str, agent: str, tool: str | None, args: dict[str, Any] | None = None, deps: list[str] | None = None) -> PlanStepDraft:
    return PlanStepDraft(key=key, title=f"Step {key}", agent=agent, tool=tool, args=args or {}, depends_on=deps or [],
                         expected_outcome="done")


def flagship_draft() -> PlanDraft:
    return PlanDraft(summary="Atlas sync", steps=[
        step("S1", "communication", "discord.read_channel", {"channel": "atlas-dev", "limit": 50}),
        step("S2", "file_data", "files.search", {"query": "Q3 notes"}),
        step("S3", "scheduler", "calendar.freebusy", {"attendees": ATTENDEES, "time_min": "2026-12-07T09:00:00+05:30",
                                                      "time_max": "2026-12-11T18:00:00+05:30", "duration_minutes": 30}),
        step("S4", "communication", None, deps=["S1", "S2"]),
        step("S5", "scheduler", "calendar.create_event", {"title": "Atlas sync", "start": "{{S3.output.start}}",
                                                          "end": "{{S3.output.end}}", "attendees": ATTENDEES,
                                                          "description": "{{S4.output}}"}, ["S3", "S4"]),
        step("S6", "communication", "gmail.send", {"to": ATTENDEES, "subject": "Atlas sync agenda", "body": "{{S4.output}}"},
             ["S4"]),
        step("S7", "communication", "discord.post_message", {"channel": "atlas-dev", "content": "{{S4.output}}"}, ["S4"]),
    ])


def check(draft: PlanDraft, role: Role = Role.MEMBER):
    return validate_plan(draft, default_catalog(), Policy.default(), role)


def test_flagship_plan_is_valid_with_correct_risk_tiers() -> None:
    result = check(flagship_draft())

    assert result.ok, result.errors
    tiers = {s.key: (s.risk_tier, s.requires_approval) for s in result.steps}
    assert tiers["S1"] == (RiskTier.READ, False)
    assert tiers["S4"] == (RiskTier.READ, False)  # reasoning step, no tool
    for key in ("S5", "S6", "S7"):
        assert tiers[key] == (RiskTier.HIGH_IMPACT, True)


def test_unknown_tool_is_rejected() -> None:
    result = check(PlanDraft(summary="x", steps=[step("S1", "communication", "gmail.delete_everything")]))

    assert not result.ok
    assert any("Unknown tool" in e for e in result.errors)


def test_tool_used_by_the_wrong_agent_is_rejected() -> None:
    result = check(PlanDraft(summary="x", steps=[step("S1", "research", "gmail.send", {"to": ATTENDEES, "subject": "s", "body": "b"})]))

    assert any("belongs to the communication agent" in e for e in result.errors)


def test_missing_required_argument_is_reported_with_field_name() -> None:
    result = check(PlanDraft(summary="x", steps=[step("S1", "communication", "gmail.send", {"to": ATTENDEES, "body": "b"})]))

    assert any("subject" in e for e in result.errors)


def test_dependency_on_missing_step_is_rejected() -> None:
    result = check(PlanDraft(summary="x", steps=[step("S1", "communication", None, deps=["S9"])]))

    assert any("S9" in e for e in result.errors)


def test_dependency_cycle_is_rejected() -> None:
    result = check(PlanDraft(summary="x", steps=[step("S1", "communication", None, deps=["S2"]),
                                                  step("S2", "communication", None, deps=["S1"])]))

    assert any("cycle" in e.lower() for e in result.errors)


def test_template_must_reference_a_declared_dependency() -> None:
    result = check(PlanDraft(summary="x", steps=[
        step("S1", "communication", None),
        step("S2", "communication", "gmail.send", {"to": ATTENDEES, "subject": "s", "body": "{{S1.output}}"}),
    ]))

    assert any("S1" in e and "depends_on" in e for e in result.errors)


def test_template_cannot_smuggle_an_unknown_argument() -> None:
    result = check(PlanDraft(summary="x", steps=[
        step("S1", "communication", None),
        step("S2", "communication", "gmail.send", {"to": ATTENDEES, "subject": "s", "body": "b",
                                                    "bcc": "{{S1.output}}"}, ["S1"]),
    ]))

    assert not result.ok
    assert any("bcc" in e for e in result.errors)


def test_template_is_accepted_in_a_union_typed_field() -> None:
    result = check(PlanDraft(summary="x", steps=[
        step("S1", "memory", None),
        step("S2", "memory", "memory.search", {"query": "Atlas", "type": "{{S1.output}}"}, ["S1"]),
    ]))

    assert result.ok, result.errors
    assert result.steps[1].deferred_fields == ("type",)


def test_duplicate_step_keys_are_rejected() -> None:
    result = check(PlanDraft(summary="x", steps=[step("S1", "communication", None), step("S1", "communication", None)]))

    assert any("Duplicate" in e for e in result.errors)


def test_too_many_steps_are_rejected() -> None:
    steps = [step(f"S{i}", "communication", None) for i in range(1, MAX_STEPS + 2)]

    result = check(PlanDraft(summary="x", steps=steps))

    assert any(str(MAX_STEPS) in e for e in result.errors)


def test_plan_without_steps_or_question_is_rejected() -> None:
    result = check(PlanDraft(summary="x", steps=[]))

    assert not result.ok


def test_clarification_request_is_valid_without_steps() -> None:
    result = check(PlanDraft(summary="x", needs_clarification=True, clarifying_question="Which Alex do you mean?"))

    assert result.ok
    assert result.clarifying_question == "Which Alex do you mean?"


def test_clarification_without_question_is_rejected() -> None:
    result = check(PlanDraft(summary="x", needs_clarification=True))

    assert not result.ok


def test_auditor_cannot_get_a_runnable_plan() -> None:
    result = check(flagship_draft(), role=Role.AUDITOR)

    assert not result.ok
    assert any("Auditor" in e for e in result.errors)


@pytest.mark.parametrize("bad_email", ["not-an-email", ""])
def test_recipients_must_look_like_email_addresses(bad_email: str) -> None:
    result = check(PlanDraft(summary="x", steps=[step("S1", "communication", "gmail.send",
                                                       {"to": [bad_email], "subject": "s", "body": "b"})]))

    assert not result.ok
