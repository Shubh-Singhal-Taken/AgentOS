"""A greeting, a thank-you or "what can you do" is answered at once, without asking an AI model to plan it."""
from __future__ import annotations

import pytest

from agentos.governance import Role
from agentos.orchestration.goal import GoalInterpretation
from agentos.orchestration.small_talk import small_talk_reply
from agentos.orchestration.states import RunStatus
from test_goal_interpretation import planning_with


def plain_interpretation() -> GoalInterpretation:
    return GoalInterpretation(intent="Read the channel", interpreted_by="fake-interpreter")


@pytest.mark.parametrize("text", ["Hi", "hi!", "  Hello  ", "hey there", "Good morning", "Namaste 🙏", "hii",
                                  "Hi AgentOS", "thanks", "Thank you!", "what can you do?", "Who are you"])
def test_greetings_thanks_and_help_get_a_fixed_reply(text: str) -> None:
    assert small_talk_reply(text)


@pytest.mark.parametrize("text", ["Hi Search for my signature", "hello, email Sam the agenda", "Hi can you help me",
                                  "thanks, now post it to #atlas-dev", "search", "help me find the budget file", ""])
def test_anything_that_asks_for_work_is_not_small_talk(text: str) -> None:
    assert small_talk_reply(text) is None


def test_a_greeting_is_answered_without_calling_any_model() -> None:
    planning, interpreter, generator, audit, profiles = planning_with([])
    run = planning.submit_goal(profiles.create("Maya", Role.MEMBER), "Hi")
    assert run.status is RunStatus.CLARIFYING
    assert run.clarifying_question and "what would you like" in run.clarifying_question.lower()
    assert interpreter.requests == [] and generator.requests == []
    asked = [e for e in audit.list(run_id=run.run_id) if e.event_type == "clarification.requested"]
    assert asked and asked[-1].payload["source"] == "small_talk"


def test_the_answer_to_a_greeting_is_planned_normally() -> None:
    planning, interpreter, generator, _, profiles = planning_with([plain_interpretation()])
    member = profiles.create("Maya", Role.MEMBER)
    asked = planning.submit_goal(member, "Hi")
    planned = planning.answer_clarification(member, asked.run_id, "Read #atlas-dev for me")
    assert planned.status is RunStatus.PLAN_READY
    assert len(interpreter.requests) == 1 and len(generator.requests) == 1
    assert interpreter.requests[0].clarifications[0][1] == "Read #atlas-dev for me"


def test_a_greeting_with_a_task_goes_to_the_model() -> None:
    planning, interpreter, generator, _, profiles = planning_with([plain_interpretation()])
    run = planning.submit_goal(profiles.create("Maya", Role.MEMBER), "Hi, read #atlas-dev for me")
    assert run.status is RunStatus.PLAN_READY
    assert len(interpreter.requests) == 1 and len(generator.requests) == 1
