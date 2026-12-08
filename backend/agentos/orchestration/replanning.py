"""Provider-independent contracts and persistent views for bounded automatic replanning."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from agentos.catalog import ToolSpec
from agentos.orchestration.goal import GoalInterpretation
from agentos.orchestration.plan import PlanDraft, PlanStepDraft


class ReplanInvalid(Exception):
    def __init__(self, errors: tuple[str, ...]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class CompletedStep:
    key: str
    title: str
    output_preview: str


@dataclass(frozen=True)
class FailedStep:
    key: str
    title: str
    tool: str
    error_class: str
    message: str
    details: tuple[str, ...]


@dataclass(frozen=True)
class ReplanRequest:
    goal: str
    interpretation: GoalInterpretation | None
    current_plan: tuple[PlanStepDraft, ...]
    completed: tuple[CompletedStep, ...]
    failed: FailedStep
    successful_keys: tuple[str, ...]
    affected_keys: tuple[str, ...]
    allowed_keys: tuple[str, ...]
    tools: tuple[ToolSpec, ...]
    local_time: str
    run_id: str | None = None


class Replanner(Protocol):
    def replan(self, request: ReplanRequest) -> PlanDraft: ...


ReplannerFactory = Callable[[], Replanner]


@dataclass(frozen=True)
class ReplanView:
    attempt_id: str
    run_id: str
    attempt: int
    trigger_step_key: str
    status: str
    reason: str
    affected_keys: tuple[str, ...]
    allowed_keys: tuple[str, ...]
    replacement_keys: tuple[str, ...]
    error: dict[str, Any] | None
    created_at: str
    finished_at: str | None
    exhausted_at: str | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> ReplanView:
        return cls(
            row["attempt_id"], row["run_id"], row["attempt"], row["trigger_step_key"], row["status"], row["reason"],
            tuple(json.loads(row["affected_keys_json"])), tuple(json.loads(row["allowed_keys_json"])),
            tuple(json.loads(row["replacement_keys_json"])),
            json.loads(row["error_json"]) if row["error_json"] else None,
            row["created_at"], row["finished_at"], row["exhausted_at"],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "attempt_id": self.attempt_id, "attempt": self.attempt, "trigger_step_key": self.trigger_step_key,
            "status": self.status, "reason": self.reason, "affected_keys": list(self.affected_keys),
            "allowed_keys": list(self.allowed_keys), "replacement_keys": list(self.replacement_keys),
            "error": self.error, "created_at": self.created_at, "finished_at": self.finished_at,
            "exhausted_at": self.exhausted_at,
        }
