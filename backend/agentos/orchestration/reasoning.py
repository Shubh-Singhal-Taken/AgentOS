"""Reasoning steps: plan steps with no tool, where an agent writes something (an agenda, a summary, a choice of time
slot) from the goal and the outputs of the steps it depends on. The engine depends only on this interface; the
LangChain implementation lives in agentos.llm.reasoner."""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from agentos.orchestration.goal import GoalInterpretation

MAX_REASONING_CHARS = 20_000
CODE_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


def structured_or_text(text: str) -> Any:
    """A reasoning step answers in text, or with one JSON object when later steps need its fields
    (for example {{S3.output.start}}). Returns the object if the whole answer is one, otherwise the text."""
    body = text.strip()
    fenced = CODE_FENCE.match(body)
    if fenced:
        body = fenced.group(1).strip()
    if body.startswith("{") and body.endswith("}"):
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            return text
        if isinstance(parsed, dict):
            return parsed
    return text


@dataclass(frozen=True)
class ReasoningInput:
    key: str
    title: str
    output: Any


@dataclass(frozen=True)
class ReasoningRequest:
    goal: str
    agent: str
    step_title: str
    expected_outcome: str
    inputs: tuple[ReasoningInput, ...]
    local_time: str
    required_fields: tuple[str, ...] = ()  # when set, the answer must be one JSON object with these fields
    # Filled by WorkerRegistry; defaults keep existing scripted reasoners and callers source-compatible.
    worker_instructions: str = ""
    output_schema: dict[str, Any] | None = None
    interpretation: GoalInterpretation | None = None
    run_id: str | None = None


class Reasoner(Protocol):
    def run(self, request: ReasoningRequest) -> str: ...


ReasonerFactory = Callable[[], Reasoner]
