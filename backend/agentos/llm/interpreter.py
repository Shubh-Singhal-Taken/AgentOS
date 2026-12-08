"""LangChain goal interpreter. Structured output is checked again by validate_interpretation before planning."""
from __future__ import annotations

from typing import Any

from langchain_core.exceptions import OutputParserException
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import ValidationError

from agentos.llm.generator import short_error
from agentos.orchestration.goal import GoalInterpretation, InterpretationInvalid, InterpretationRequest
from agentos.orchestration.planner import LlmUnavailable
from agentos.orchestration.resources import UsageRecorder, record_response_usage, structured_parts

SYSTEM_PROMPT = """You are the Goal Interpreter for AgentOS. Extract a typed, source-grounded interpretation; do not plan
or perform actions. Cover people, dates/times/timezones, channels, constraints, other entities, expected outcomes,
missing information and ambiguities. Use the supplied local time to resolve relative dates without guessing.
Rules:
1. Every extracted item needs provenance: source goal or the one-based clarification answer index, plus an exact
   contiguous raw excerpt. Names, channel names, entity values and ambiguity subjects must occur in that excerpt.
2. Never invent people, addresses, channels, dates, times, constraints, outcomes or ambiguity candidates. If required
   information is absent, add missing_information; if it has multiple possible meanings, add an ambiguity.
3. A required unresolved missing item or ambiguity needs a concrete question and resolution_status needs_clarification.
   Do not ask about optional details that can be planned around. Never mark required unresolved items resolved.
4. Use timezone-aware ISO 8601 date-times and valid IANA timezone names or UTC offsets. Leave an unknown date/time
   unresolved rather than fabricating one.
5. Rebuild from the original goal and every clarification answer. Use later answers to resolve earlier unknowns, but
   do not silently carry forward a value contradicted by a later answer.
6. Return only the requested structured GoalInterpretation."""


def build_interpretation_messages(request: InterpretationRequest) -> list[BaseMessage]:
    parts = [f"User's local time: {request.local_time}", f"Goal: {request.goal}"]
    if request.clarifications:
        parts += ["", "Clarification answers, in order:"]
        for index, (question, answer) in enumerate(request.clarifications, 1):
            parts += [f"Clarification {index} question: {question}", f"Clarification {index} answer: {answer}"]
    else:
        parts += ["", "There are no clarification answers yet."]
    if request.previous_errors:
        parts += ["", "Your previous interpretation was rejected. Correct every issue without adding new values:",
                  *(f"- {error}" for error in request.previous_errors)]
    return [SystemMessage(SYSTEM_PROMPT), HumanMessage("\n".join(parts))]


def _invalid(location: str, message: str = "invalid structured interpretation") -> InterpretationInvalid:
    return InterpretationInvalid((f"{location}: {message}",))


class LangChainGoalInterpreter:
    def __init__(self, model: BaseChatModel, provider_label: str, mask: tuple[str, ...] = (),
                 structured_method: str | None = None, usage: UsageRecorder | None = None) -> None:
        self._structured = (model.with_structured_output(GoalInterpretation, method=structured_method, include_raw=True)
                            if structured_method else model.with_structured_output(GoalInterpretation, include_raw=True))
        self._usage = usage
        self._label = provider_label
        self._mask = tuple(item for item in mask if item)

    def interpret(self, request: InterpretationRequest) -> GoalInterpretation:
        try:
            result: Any = self._structured.invoke(build_interpretation_messages(request))
            result, raw = structured_parts(result)
            record_response_usage(self._usage, request.run_id, raw)
            if isinstance(result, dict):
                result = GoalInterpretation.model_validate(result)
        except (OutputParserException, ValidationError) as exc:
            raise _invalid("result") from exc
        except Exception as exc:
            raise LlmUnavailable(
                f"{self._label} could not interpret the goal ({short_error(exc, self._mask)}).") from exc
        if not isinstance(result, GoalInterpretation):
            raise _invalid("result", "provider returned no usable interpretation")
        return result.model_copy(update={"interpreted_by": self._label})
