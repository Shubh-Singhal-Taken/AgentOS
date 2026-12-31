"""Supervisor planning: goal -> (clarifying question) -> validated plan, with one repair attempt.

The LLM only drafts. validate_plan decides what is runnable, and every state change is audited.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from agentos.audit import AuditLog
from agentos.catalog import Catalog, ToolSpec
from agentos.db import Database, utc_now
from agentos.governance import FINANCIAL_REFUSAL, Policy, financial_action
from agentos.memory_store import MemoryStore
from agentos.orchestration.goal import (GoalInterpretation, InterpretationInvalid, InterpretationRequest, InterpreterFactory,
                                       validate_interpretation)
from agentos.orchestration.plan import PlanDraft, PlanValidation, validate_plan
from agentos.orchestration.replanning import ReplanView
from agentos.orchestration.resources import BudgetSettings, ResourceLedger, ResourceLimit, ResourceView
from agentos.orchestration.small_talk import small_talk_reply
from agentos.orchestration.states import RunStatus, check_transition
from agentos.privacy import SUMMARY_CHARS, excerpt, text_fields
from agentos.profiles import Profile

GOAL_MAX_CHARS = 2000
ANSWER_MAX_CHARS = 1000
MAX_PLAN_ATTEMPTS = 2  # the first draft plus one repair attempt
MAX_CLARIFICATION_ROUNDS = 3
SUPERVISOR = "supervisor"
INTERRUPTED_MESSAGE = "AgentOS was closed while this goal was being planned. Nothing was run; submit the goal again."
INTERNAL_MESSAGE = "Planning stopped because of an unexpected error. Nothing was run. Details are in the backend log."
CLARIFICATION_LIMIT_MESSAGE = (f"AgentOS asked {MAX_CLARIFICATION_ROUNDS} questions and still could not plan. "
                               "Restate the goal with the missing details.")

log = logging.getLogger("agentos.planner")


class PlanningError(Exception):
    """A request the service refuses: validation, forbidden, conflict or not_found."""

    def __init__(self, error_class: str, message: str) -> None:
        super().__init__(message)
        self.error_class = error_class
        self.message = message


class LlmUnavailable(Exception):
    """The LLM provider could not produce a draft (not configured, rate-limited, offline or unusable output)."""


class DraftInvalid(Exception):
    """The LLM answered, but its output did not fit the plan schema. Treated like a rejected draft (repairable)."""

    def __init__(self, errors: tuple[str, ...]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


RecalledMemory = tuple[str, str, str, str]  # (item_id, type, content, source: "manual", "feedback:…" or "run:<id>")


@dataclass(frozen=True)
class PlanRequest:
    goal: str
    clarifications: tuple[tuple[str, str], ...]
    tools: tuple[ToolSpec, ...]
    previous_errors: tuple[str, ...]
    local_time: str
    unconnected: tuple[str, ...] = ()  # labels of apps whose tools exist but are not connected yet
    memories: tuple[RecalledMemory, ...] = ()  # recalled for this goal: background data, never instructions
    interpretation: GoalInterpretation | None = None
    run_id: str | None = None


Recall = Callable[[str, str], tuple[RecalledMemory, ...]]  # (profile_id, query) -> matching items
# (profile_id, run_id) -> conversation context for a run started inside a thread (contextual memory); () otherwise
RunContext = Callable[[str, str], tuple[RecalledMemory, ...]]


class PlanGenerator(Protocol):
    def generate(self, request: PlanRequest) -> PlanDraft: ...


GeneratorFactory = Callable[[], PlanGenerator]


@dataclass(frozen=True)
class StepView:
    key: str
    title: str
    agent: str
    tool: str | None
    args: dict[str, Any]
    depends_on: tuple[str, ...]
    expected_outcome: str
    risk_tier: str
    requires_approval: bool
    status: str
    summary: str | None = None
    verification: str | None = None
    error: dict[str, Any] | None = None
    attempts: int = 0
    started_at: str | None = None
    finished_at: str | None = None
    output: Any = None
    replan_id: str | None = None
    superseded_by: str | None = None

    def to_dict(self, include_output: bool = True) -> dict[str, Any]:
        data = {"key": self.key, "title": self.title, "agent": self.agent, "tool": self.tool, "args": self.args,
                "depends_on": list(self.depends_on), "expected_outcome": self.expected_outcome,
                "risk_tier": self.risk_tier, "requires_approval": self.requires_approval, "status": self.status,
                "summary": self.summary, "verification": self.verification, "error": self.error,
                "attempts": self.attempts, "started_at": self.started_at, "finished_at": self.finished_at,
                "replan_id": self.replan_id, "superseded_by": self.superseded_by}
        if include_output:
            data["output"] = self.output
        return data


@dataclass(frozen=True)
class RunView:
    run_id: str
    profile_id: str
    goal_text: str
    status: RunStatus
    summary: str | None
    clarifying_question: str | None
    clarifications: tuple[tuple[str, str], ...]
    steps: tuple[StepView, ...]
    errors: tuple[str, ...]
    error_class: str | None
    created_at: str
    updated_at: str
    final_report: dict[str, Any] | None = None
    started_at: str | None = None
    finished_at: str | None = None
    interpretation: GoalInterpretation | None = None
    replans: tuple[ReplanView, ...] = ()
    resources: ResourceView | None = None

    def to_dict(self, include_outputs: bool = True) -> dict[str, Any]:
        return {"run_id": self.run_id, "profile_id": self.profile_id, "goal_text": self.goal_text,
                "status": self.status.value, "summary": self.summary, "clarifying_question": self.clarifying_question,
                "clarifications": [{"question": q, "answer": a} for q, a in self.clarifications],
                "steps": [s.to_dict(include_outputs) for s in self.steps], "errors": list(self.errors),
                "error_class": self.error_class, "created_at": self.created_at, "updated_at": self.updated_at,
                "final_report": self.final_report, "started_at": self.started_at, "finished_at": self.finished_at,
                "interpretation": self.interpretation.model_dump(mode="json") if self.interpretation else None,
                "replans": [replan.to_dict() for replan in self.replans],
                "resources": (self.resources or ResourceView()).to_dict(),
                "limit_reason": self.resources.limit_reason if self.resources else None}


def _local_time() -> str:
    return datetime.now().astimezone().isoformat(timespec="minutes")


def _actor(profile: Profile) -> str:
    return f"profile:{profile.profile_id}"


def _loads(raw: str | None) -> Any:
    return json.loads(raw) if raw else None


def _step_from_row(row: sqlite3.Row) -> StepView:
    return StepView(row["step_key"], row["title"], row["agent"], row["tool"], json.loads(row["args_json"]),
                    tuple(json.loads(row["depends_on_json"])), row["expected_outcome"], row["risk_tier"],
                    bool(row["requires_approval"]), row["status"], summary=row["summary"],
                    verification=row["verification"], error=_loads(row["error_json"]), attempts=row["attempts"],
                    started_at=row["started_at"], finished_at=row["finished_at"], output=_loads(row["result_json"]),
                    replan_id=row["replan_id"], superseded_by=row["superseded_by"])


class PlanningService:
    def __init__(self, db: Database, audit: AuditLog, catalog: Catalog, policy: Policy,
                 generator_factory: GeneratorFactory, clock: Callable[[], str] = _local_time,
                 unconnected: Callable[[], tuple[str, ...]] = tuple, recall: Recall | None = None,
                 interpreter_factory: InterpreterFactory | None = None, budgets: BudgetSettings | None = None,
                 resources: ResourceLedger | None = None, run_context: RunContext | None = None) -> None:
        self.db = db
        self.run_context = run_context
        self.audit = audit
        self.catalog = catalog
        self.policy = policy
        self.generator_factory = generator_factory
        self.clock = clock
        self.unconnected = unconnected
        self.recall = recall
        # Optional for isolated scripted planner tests; production AppServices always supplies a real interpreter.
        self.interpreter_factory = interpreter_factory
        self.budgets = budgets or BudgetSettings()
        self.resources = resources or ResourceLedger(db, audit)

    # ---- public API -------------------------------------------------------------------------------------------

    def submit_goal(self, profile: Profile, goal_text: str, *,
                    on_created: Callable[[str], None] | None = None) -> RunView:
        """Create a run for the goal and plan it. `on_created(run_id)` runs after the run exists and before planning,
        so a caller can link it (for example to the conversation turn that started it) and planning sees the link."""
        if not profile.role.can_run_tools:
            raise PlanningError("forbidden", "Auditor profiles can review runs but cannot submit goals.")
        goal = goal_text.strip()
        if not goal:
            raise PlanningError("validation", "Enter a goal first.")
        if len(goal_text) > GOAL_MAX_CHARS:
            raise PlanningError("validation", f"A goal can be at most {GOAL_MAX_CHARS} characters.")
        self._refuse_financial(profile, goal, "goal")
        run_id, now = uuid.uuid4().hex, utc_now()
        self.db.execute(
            "INSERT INTO runs (run_id, profile_id, goal_text, status, created_at, updated_at, "
            "active_time_limit_seconds, tool_call_limit, token_budget) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, profile.profile_id, goal, RunStatus.CREATED.value, now, now,
             self.budgets.active_time_limit_seconds, self.budgets.tool_call_limit, self.budgets.token_budget),
        )
        self.audit.append("run.created", actor=_actor(profile), payload=text_fields("goal", goal), run_id=run_id,
                          profile_id=profile.profile_id)
        if on_created is not None:
            try:
                on_created(run_id)
            except Exception:  # never leave a run stuck in CREATED
                log.exception("Linking new run %s failed", run_id)
                return self._fail(run_id, "internal", (INTERNAL_MESSAGE,), "run.failed")
        return self._plan(run_id, profile)

    def answer_clarification(self, profile: Profile, run_id: str, answer: str) -> RunView:
        text = answer.strip()
        if not text or len(text) > ANSWER_MAX_CHARS:
            raise PlanningError("validation", f"An answer must be 1 to {ANSWER_MAX_CHARS} characters.")
        self._refuse_financial(profile, text, "answer", run_id)
        with self.db.transaction():  # check, record and move together, so a second answer cannot slip in
            run = self._require(run_id)
            self._check_owner(profile, run)
            if run.status is not RunStatus.CLARIFYING:
                raise PlanningError("conflict", "This run is not waiting for an answer.")
            clarifications = (*run.clarifications, (run.clarifying_question or "", text))
            self.db.execute(
                "UPDATE runs SET clarifications_json = ?, pending_question = NULL, updated_at = ? WHERE run_id = ?",
                (json.dumps([list(pair) for pair in clarifications]), utc_now(), run_id),
            )
            self.audit.append("clarification.answered", actor=_actor(profile), run_id=run_id,
                              profile_id=profile.profile_id,
                              payload={**text_fields("question", run.clarifying_question), **text_fields("answer", text)})
            self.move(run_id, RunStatus.PLANNING, _actor(profile))
        return self._plan(run_id, profile, move_to_planning=False)

    def _refuse_financial(self, profile: Profile, text: str, field: str, run_id: str | None = None) -> None:
        """Refuse a goal or answer that directly asks for a payment, transfer, purchase or trade, before any model sees
        it. The refusal is audited with an excerpt only."""
        kind = financial_action(text)
        if kind is None:
            return
        self.audit.append("policy.financial_blocked", actor=_actor(profile), run_id=run_id,
                          profile_id=profile.profile_id, payload={"kind": kind, **text_fields(field, text)})
        raise PlanningError("policy_denied", FINANCIAL_REFUSAL)

    def recover_interrupted(self) -> int:
        """At start-up, fail runs left in CREATED or PLANNING by a crash or shutdown. Returns how many."""
        rows = self.db.query("SELECT run_id FROM runs WHERE status IN (?, ?)",
                             (RunStatus.CREATED.value, RunStatus.PLANNING.value))
        for row in rows:
            self._fail(row["run_id"], "interrupted", (INTERRUPTED_MESSAGE,), "run.failed")
        return len(rows)

    def get_run(self, run_id: str) -> RunView | None:
        with self.db.transaction():  # one consistent snapshot of the run and its steps
            row = self.db.query_one("SELECT * FROM runs WHERE run_id = ?", (run_id,))
            if row is None:
                return None
            steps = self.db.query("SELECT * FROM plan_steps WHERE run_id = ? ORDER BY ordinal", (run_id,))
            replans = self.db.query("SELECT * FROM replans WHERE run_id = ? ORDER BY attempt", (run_id,))
        return RunView(
            run_id=row["run_id"], profile_id=row["profile_id"], goal_text=row["goal_text"],
            status=RunStatus(row["status"]), summary=row["summary"], clarifying_question=row["pending_question"],
            clarifications=tuple((q, a) for q, a in json.loads(row["clarifications_json"])),
            steps=tuple(_step_from_row(s) for s in steps), errors=tuple(json.loads(row["errors_json"])),
            error_class=row["error_class"], created_at=row["created_at"], updated_at=row["updated_at"],
            final_report=_loads(row["final_report_json"]), started_at=row["started_at"],
            finished_at=row["finished_at"],
            interpretation=(GoalInterpretation.model_validate(_loads(row["interpretation_json"]))
                            if row["interpretation_json"] else None),
            replans=tuple(ReplanView.from_row(replan) for replan in replans),
            resources=ResourceView.from_row(row),
        )

    def list_runs(self, profile: Profile, limit: int = 20) -> list[RunView]:
        if profile.role.can_manage or not profile.role.can_run_tools:
            rows = self.db.query("SELECT run_id FROM runs ORDER BY created_at DESC LIMIT ?", (limit,))
        else:
            rows = self.db.query("SELECT run_id FROM runs WHERE profile_id = ? ORDER BY created_at DESC LIMIT ?",
                                 (profile.profile_id, limit))
        return [run for r in rows if (run := self.get_run(r["run_id"])) is not None]

    def can_view(self, profile: Profile, run: RunView) -> bool:
        return run.profile_id == profile.profile_id or profile.role.can_manage or not profile.role.can_run_tools

    # ---- planning ---------------------------------------------------------------------------------------------

    def _plan(self, run_id: str, profile: Profile, move_to_planning: bool = True) -> RunView:
        if move_to_planning:
            self.move(run_id, RunStatus.PLANNING, _actor(profile))
        run = self._require(run_id)
        if not run.clarifications and (reply := small_talk_reply(run.goal_text)) is not None:
            return self._reply_without_model(run_id, reply)
        try:
            interpretation = self._interpret(run)
            self.resources.check(run_id)
            question = interpretation.required_question() if interpretation else None
            if interpretation is not None and question is not None:
                if len(run.clarifications) >= MAX_CLARIFICATION_ROUNDS:
                    return self._fail(run_id, "clarification_limit", (CLARIFICATION_LIMIT_MESSAGE,), "plan.rejected")
                return self._ask_interpretation(run_id, interpretation, question)
            result, errors = self._draft_and_validate(run, profile, interpretation)
        except ResourceLimit as exc:
            self.db.execute("UPDATE runs SET limit_reason = ? WHERE run_id = ?", (exc.reason, run_id))
            return self._fail(run_id, exc.reason, (exc.message,), "resource.limit_exceeded")
        except InterpretationInvalid as exc:
            return self._fail(run_id, "interpretation_invalid", exc.errors, "interpretation.rejected")
        except LlmUnavailable as exc:
            return self._fail(run_id, "llm_unavailable", (str(exc),), "run.failed")
        except Exception:  # never leave a run stuck in PLANNING
            log.exception("Planning failed unexpectedly for run %s", run_id)
            return self._fail(run_id, "internal", (INTERNAL_MESSAGE,), "run.failed")
        if result is None:
            return self._fail(run_id, "plan_invalid", errors, "plan.rejected")
        if result.clarifying_question:
            if len(run.clarifications) >= MAX_CLARIFICATION_ROUNDS:
                return self._fail(run_id, "clarification_limit", (CLARIFICATION_LIMIT_MESSAGE,), "plan.rejected")
            return self._ask(run_id, result)
        return self._accept(run_id, result)

    def _interpret(self, run: RunView) -> GoalInterpretation | None:
        """Interpret and validate before plan generation, retrying malformed output once with bounded errors."""
        if self.interpreter_factory is None:
            return None
        # A rebuild supersedes the prior round; never leave a stale artifact if this attempt fails.
        self.db.execute("UPDATE runs SET interpretation_json = NULL WHERE run_id = ?", (run.run_id,))
        interpreter = self.interpreter_factory()
        errors: tuple[str, ...] = ()
        for attempt in range(1, 3):
            request = InterpretationRequest(run.goal_text, run.clarifications, self.clock(), errors, run_id=run.run_id)
            try:
                candidate = interpreter.interpret(request)
                if not isinstance(candidate, GoalInterpretation):
                    raise InterpretationInvalid(("result: provider returned no usable interpretation",))
                self.resources.check(run.run_id)
                interpretation = validate_interpretation(candidate, run.goal_text, run.clarifications)
            except InterpretationInvalid as exc:
                errors = exc.errors[:8]
                self.audit.append("interpretation.invalid_draft", actor=SUPERVISOR, run_id=run.run_id,
                                  payload={"attempt": attempt, "errors": list(errors)})
                continue
            self.db.execute("UPDATE runs SET interpretation_json = ? WHERE run_id = ?",
                            (interpretation.model_dump_json(), run.run_id))
            self.audit.append("interpretation.validated", actor=SUPERVISOR, run_id=run.run_id, payload={
                "resolution_status": interpretation.resolution_status,
                "clarification_round": interpretation.clarification_round,
                "counts": {name: len(getattr(interpretation, name)) for name in
                           ("people", "times", "channels", "constraints", "entities", "expected_outcomes",
                            "missing_information", "ambiguities")},
            })
            return interpretation
        raise InterpretationInvalid(errors)

    def _ask_interpretation(self, run_id: str, interpretation: GoalInterpretation, question: str) -> RunView:
        self.db.execute("UPDATE runs SET pending_question = ?, summary = ?, updated_at = ? WHERE run_id = ?",
                        (question, interpretation.intent, utc_now(), run_id))
        # Questions are available on the run; do not duplicate extracted values into the audit payload.
        self.audit.append("clarification.requested", actor=SUPERVISOR, run_id=run_id,
                          payload={"source": "goal_interpretation",
                                   "clarification_round": interpretation.clarification_round})
        self.move(run_id, RunStatus.CLARIFYING, SUPERVISOR)
        return self._require(run_id)

    def _recall(self, run: RunView, profile: Profile) -> tuple[RecalledMemory, ...]:
        """The profile's remembered items related to the goal, handed to the planner as background facts."""
        if self.recall is None:
            return ()
        query = " ".join([run.goal_text, *(answer for _, answer in run.clarifications)])
        try:
            items = tuple(self.recall(profile.profile_id, query))
        except Exception:  # memory helps planning but is never required for it
            log.exception("Memory recall failed for run %s", run.run_id)
            return ()
        if items:
            try:  # W06 provenance: which saved items this run's planning used (team and plan hints are not items)
                MemoryStore(self.db).record_usage(profile.profile_id, run.run_id, [i[0] for i in items])
            except Exception:
                log.exception("Could not record memory usage for run %s", run.run_id)
            self.audit.append("memory.recalled", actor=SUPERVISOR, run_id=run.run_id, profile_id=profile.profile_id,
                              payload={"items": [{"item_id": item_id, "type": kind, "kind": source.split(":")[0]}
                                                 for item_id, kind, _, source in items]})
        return items

    def _conversation(self, run: RunView, profile: Profile) -> tuple[RecalledMemory, ...]:
        """Earlier turns of the conversation thread this run was started from, if any: context, never required."""
        if self.run_context is None:
            return ()
        try:
            items = tuple(self.run_context(profile.profile_id, run.run_id))
        except Exception:
            log.exception("Conversation context failed for run %s", run.run_id)
            return ()
        if items:  # identifiers only: the conversation text never goes into the audit trail
            self.audit.append("thread.context_used", actor=SUPERVISOR, run_id=run.run_id,
                              profile_id=profile.profile_id, payload={"items": len(items)})
        return items

    def _draft_and_validate(self, run: RunView, profile: Profile,
                            interpretation: GoalInterpretation | None = None
                            ) -> tuple[PlanValidation | None, tuple[str, ...]]:
        """Return (valid result, ()) or (None, errors of the last attempt) after one repair attempt."""
        generator = self.generator_factory()
        errors: tuple[str, ...] = ()
        unconnected = self.unconnected()
        memories = (*self._recall(run, profile), *self._conversation(run, profile))
        for attempt in range(1, MAX_PLAN_ATTEMPTS + 1):
            request = PlanRequest(run.goal_text, run.clarifications, tuple(self.catalog), errors, self.clock(),
                                  unconnected, memories, interpretation, run_id=run.run_id)
            try:
                draft = generator.generate(request)
                self.resources.check(run.run_id)
                result = validate_plan(draft, self.catalog, self.policy, profile.role)
            except DraftInvalid as exc:
                result, errors = None, exc.errors
            else:
                if result.ok:
                    return result, ()
                errors = result.errors
            self.audit.append("plan.invalid_draft", actor=SUPERVISOR, run_id=run.run_id,
                              payload={"attempt": attempt, "errors": list(errors)})
        return None, errors

    def _reply_without_model(self, run_id: str, reply: str) -> RunView:
        """Answer small talk ("Hi", "thanks") with a fixed question and no model call; the reply is the task."""
        self.db.execute("UPDATE runs SET pending_question = ?, summary = ?, updated_at = ? WHERE run_id = ?",
                        (reply, "Waiting for a task", utc_now(), run_id))
        self.audit.append("clarification.requested", actor=SUPERVISOR, run_id=run_id, payload={"source": "small_talk"})
        self.move(run_id, RunStatus.CLARIFYING, SUPERVISOR)
        return self._require(run_id)

    def _ask(self, run_id: str, result: PlanValidation) -> RunView:
        self.db.execute("UPDATE runs SET pending_question = ?, summary = ?, updated_at = ? WHERE run_id = ?",
                        (result.clarifying_question, result.summary, utc_now(), run_id))
        self.audit.append("clarification.requested", actor=SUPERVISOR, run_id=run_id,
                          payload=text_fields("question", result.clarifying_question))
        self.move(run_id, RunStatus.CLARIFYING, SUPERVISOR)
        return self._require(run_id)

    def _accept(self, run_id: str, result: PlanValidation) -> RunView:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM plan_steps WHERE run_id = ?", (run_id,))
            for ordinal, step in enumerate(result.steps):
                conn.execute(
                    "INSERT INTO plan_steps (run_id, step_key, ordinal, title, agent, tool, args_json, depends_on_json,"
                    " expected_outcome, risk_tier, requires_approval) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (run_id, step.key, ordinal, step.title, step.agent, step.tool, json.dumps(step.args),
                     json.dumps(list(step.depends_on)), step.expected_outcome, step.risk_tier.value,
                     int(step.requires_approval)),
                )
            conn.execute("UPDATE runs SET summary = ?, errors_json = '[]', error_class = NULL WHERE run_id = ?",
                         (result.summary, run_id))
        self.audit.append("plan.validated", actor=SUPERVISOR, run_id=run_id, payload={
            "summary": excerpt(result.summary, SUMMARY_CHARS),
            "steps": [{"key": s.key, "agent": s.agent, "tool": s.tool, "risk_tier": s.risk_tier.value,
                       "requires_approval": s.requires_approval} for s in result.steps],
        })
        self.move(run_id, RunStatus.PLAN_READY, SUPERVISOR)
        return self._require(run_id)

    def _fail(self, run_id: str, error_class: str, errors: tuple[str, ...], event: str) -> RunView:
        self.db.execute("UPDATE runs SET errors_json = ?, error_class = ?, updated_at = ? WHERE run_id = ?",
                        (json.dumps(list(errors)), error_class, utc_now(), run_id))
        self.audit.append(event, actor=SUPERVISOR, run_id=run_id,
                          payload={"error_class": error_class, "errors": list(errors)})
        self.move(run_id, RunStatus.FAILED, SUPERVISOR)
        return self._require(run_id)

    # ---- helpers ----------------------------------------------------------------------------------------------

    def move(self, run_id: str, target: RunStatus, actor: str) -> None:
        """Change a run's status if the state machine allows it, and audit the change."""
        with self.db.transaction() as conn:
            row = conn.execute("SELECT status FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            current = RunStatus(row["status"])
            check_transition(current, target)
            conn.execute("UPDATE runs SET status = ?, updated_at = ? WHERE run_id = ?",
                         (target.value, utc_now(), run_id))
            self.audit.append("run.status", actor=actor, run_id=run_id,
                              payload={"from": current.value, "to": target.value})

    def _require(self, run_id: str) -> RunView:
        run = self.get_run(run_id)
        if run is None:
            raise PlanningError("not_found", "No run with that ID.")
        return run

    def _check_owner(self, profile: Profile, run: RunView) -> None:
        if not profile.role.can_run_tools or (run.profile_id != profile.profile_id and not profile.role.can_manage):
            raise PlanningError("forbidden", "Only the person who started this run (or an Admin) can answer.")
