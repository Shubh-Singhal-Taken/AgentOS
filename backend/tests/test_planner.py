"""Planning service: run states, repair attempt, clarification loop, failures, and the audit trail."""
from collections.abc import Sequence

import pytest

from agentos.audit import AuditLog
from agentos.catalog import default_catalog
from agentos.db import Database
from agentos.governance import Policy, Role
from agentos.orchestration.plan import PlanDraft, PlanStepDraft
from agentos.orchestration.planner import (
    MAX_CLARIFICATION_ROUNDS,
    DraftInvalid,
    LlmUnavailable,
    PlanningError,
    PlanningService,
    PlanRequest,
)
from agentos.orchestration.states import InvalidTransition, RunStatus, check_transition
from agentos.profiles import ProfileStore


class ScriptedGenerator:
    """Returns prepared drafts in order and records every request it receives."""

    def __init__(self, outcomes: Sequence[PlanDraft | Exception]) -> None:
        self.outcomes = list(outcomes)
        self.requests: list[PlanRequest] = []

    def generate(self, request: PlanRequest) -> PlanDraft:
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def read_plan() -> PlanDraft:
    return PlanDraft(summary="Brief", steps=[
        PlanStepDraft(key="S1", title="Read #atlas-dev", agent="communication", tool="discord.read_channel",
                      args={"channel": "atlas-dev"}, expected_outcome="Recent messages"),
        PlanStepDraft(key="S2", title="Summarise", agent="communication", tool=None, depends_on=["S1"],
                      expected_outcome="Summary"),
    ])


def broken_plan() -> PlanDraft:
    return PlanDraft(summary="Broken", steps=[
        PlanStepDraft(key="S1", title="Bad", agent="communication", tool="no.such_tool", expected_outcome="x")])


def make_service(outcomes: Sequence[PlanDraft | Exception]) -> tuple[PlanningService, ScriptedGenerator, AuditLog, ProfileStore]:
    db = Database.in_memory()
    audit = AuditLog(db)
    generator = ScriptedGenerator(outcomes)
    service = PlanningService(db, audit, default_catalog(), Policy.default(), lambda: generator)
    return service, generator, audit, ProfileStore(db)


def test_valid_plan_reaches_plan_ready_and_is_audited() -> None:
    service, _, audit, profiles = make_service([read_plan()])
    member = profiles.create("Maya", Role.MEMBER)

    run = service.submit_goal(member, "Brief me on #atlas-dev")

    assert run.status is RunStatus.PLAN_READY
    assert [s.key for s in run.steps] == ["S1", "S2"]
    types = [e.event_type for e in audit.list(run_id=run.run_id)]
    assert types[0] == "run.created"
    assert "plan.validated" in types
    assert audit.verify().verified


def test_invalid_draft_gets_one_repair_attempt_with_the_errors() -> None:
    service, generator, _, profiles = make_service([broken_plan(), read_plan()])
    member = profiles.create("Maya", Role.MEMBER)

    run = service.submit_goal(member, "Brief me")

    assert run.status is RunStatus.PLAN_READY
    assert len(generator.requests) == 2
    assert any("Unknown tool" in e for e in generator.requests[1].previous_errors)


def test_twice_invalid_draft_fails_honestly() -> None:
    service, _, audit, profiles = make_service([broken_plan(), broken_plan()])
    member = profiles.create("Maya", Role.MEMBER)

    run = service.submit_goal(member, "Brief me")

    assert run.status is RunStatus.FAILED
    assert run.errors
    assert "plan.rejected" in [e.event_type for e in audit.list(run_id=run.run_id)]


def test_clarification_loop_passes_the_answer_back_to_the_planner() -> None:
    question = PlanDraft(summary="?", needs_clarification=True, clarifying_question="Which Alex?")
    service, generator, _, profiles = make_service([question, read_plan()])
    member = profiles.create("Maya", Role.MEMBER)

    asked = service.submit_goal(member, "Meet Alex")
    answered = service.answer_clarification(member, asked.run_id, "Alex Kim")

    assert asked.status is RunStatus.CLARIFYING
    assert asked.clarifying_question == "Which Alex?"
    assert answered.status is RunStatus.PLAN_READY
    assert generator.requests[1].clarifications == (("Which Alex?", "Alex Kim"),)


def test_llm_outage_fails_the_run_with_a_clear_class() -> None:
    service, _, _, profiles = make_service([LlmUnavailable("rate limited")])
    member = profiles.create("Maya", Role.MEMBER)

    run = service.submit_goal(member, "Brief me")

    assert run.status is RunStatus.FAILED
    assert run.error_class == "llm_unavailable"


@pytest.mark.parametrize("goal", ["", "   ", "x" * 2001])
def test_empty_or_overlong_goal_is_rejected(goal: str) -> None:
    service, _, _, profiles = make_service([])
    member = profiles.create("Maya", Role.MEMBER)

    with pytest.raises(PlanningError) as caught:
        service.submit_goal(member, goal)
    assert caught.value.error_class == "validation"


def test_auditor_cannot_submit_goals() -> None:
    service, _, _, profiles = make_service([])
    profiles.create("Arjun", Role.ADMIN)
    auditor = profiles.create("Tomás", Role.AUDITOR)

    with pytest.raises(PlanningError) as caught:
        service.submit_goal(auditor, "Brief me")
    assert caught.value.error_class == "forbidden"


def test_answering_when_no_question_is_pending_is_a_conflict() -> None:
    service, _, _, profiles = make_service([read_plan()])
    member = profiles.create("Maya", Role.MEMBER)
    run = service.submit_goal(member, "Brief me")

    with pytest.raises(PlanningError) as caught:
        service.answer_clarification(member, run.run_id, "anything")
    assert caught.value.error_class == "conflict"


def test_malformed_llm_output_gets_the_repair_attempt() -> None:
    service, generator, _, profiles = make_service([DraftInvalid(("steps.0.key: bad key",)), read_plan()])
    member = profiles.create("Maya", Role.MEMBER)

    run = service.submit_goal(member, "Brief me")

    assert run.status is RunStatus.PLAN_READY
    assert generator.requests[1].previous_errors == ("steps.0.key: bad key",)


def test_unexpected_error_fails_the_run_instead_of_leaving_it_planning() -> None:
    service, _, audit, profiles = make_service([RuntimeError("boom")])
    member = profiles.create("Maya", Role.MEMBER)

    run = service.submit_goal(member, "Brief me")

    assert run.status is RunStatus.FAILED
    assert run.error_class == "internal"
    assert "run.failed" in [e.event_type for e in audit.list(run_id=run.run_id)]


def test_runs_interrupted_during_planning_are_failed_at_startup() -> None:
    service, _, _, profiles = make_service([])
    member = profiles.create("Maya", Role.MEMBER)
    service.db.execute(
        "INSERT INTO runs (run_id, profile_id, goal_text, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        ("a" * 32, member.profile_id, "Brief me", RunStatus.PLANNING.value, "t", "t"),
    )

    recovered = service.recover_interrupted()

    run = service.get_run("a" * 32)
    assert recovered == 1
    assert run is not None and run.status is RunStatus.FAILED
    assert run.error_class == "interrupted"


def test_clarifying_questions_are_capped() -> None:
    question = PlanDraft(summary="?", needs_clarification=True, clarifying_question="Which one?")
    service, _, _, profiles = make_service([question] * (MAX_CLARIFICATION_ROUNDS + 1))
    member = profiles.create("Maya", Role.MEMBER)

    run = service.submit_goal(member, "Meet them")
    for _ in range(MAX_CLARIFICATION_ROUNDS):
        run = service.answer_clarification(member, run.run_id, "the first one")

    assert run.status is RunStatus.FAILED
    assert run.error_class == "clarification_limit"


def test_state_machine_rejects_skipping_planning() -> None:
    with pytest.raises(InvalidTransition):
        check_transition(RunStatus.CREATED, RunStatus.RUNNING)
