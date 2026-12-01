"""Converting the LLM's structured output into a PlanDraft: malformed output becomes a repairable DraftInvalid."""
import pytest

from agentos.llm.generator import LlmPlan, LlmPlanStep, draft_from_llm
from agentos.orchestration.planner import DraftInvalid


def llm_step(**overrides: object) -> LlmPlanStep:
    fields = {"key": "S1", "title": "Read", "agent": "communication", "tool": "discord.read_channel",
              "args_json": '{"channel": "atlas-dev"}', "depends_on": [], "expected_outcome": "Messages"}
    return LlmPlanStep(**{**fields, **overrides})


def test_valid_output_becomes_a_draft_with_parsed_arguments() -> None:
    draft = draft_from_llm(LlmPlan(summary="Brief", steps=[llm_step()]))

    assert draft.steps[0].args == {"channel": "atlas-dev"}


def test_bad_step_key_raises_a_repairable_error_naming_the_field() -> None:
    with pytest.raises(DraftInvalid) as caught:
        draft_from_llm(LlmPlan(summary="Brief", steps=[llm_step(key="step1")]))

    assert any("key" in e for e in caught.value.errors)


def test_overlong_summary_is_repairable_not_a_crash() -> None:
    with pytest.raises(DraftInvalid):
        draft_from_llm(LlmPlan(summary="x" * 401, steps=[llm_step()]))


def test_args_that_are_not_json_are_kept_so_validation_reports_them() -> None:
    draft = draft_from_llm(LlmPlan(summary="Brief", steps=[llm_step(args_json="channel=atlas-dev")]))

    assert draft.steps[0].args == {"args_json": "channel=atlas-dev"}
