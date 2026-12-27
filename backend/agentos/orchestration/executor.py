"""Execution engine: runs a validated plan, in parallel wherever the plan's dependencies allow.

A custom engine replaces LangGraph (see docs/product/AGENTOS_BUILD_PLAN.md, "Engine decision"):
- All state lives in SQLite (plan_steps, approvals, tool_calls), so a run survives a restart and every step is audited.
- One coordinator per run decides what can start; steps run in a shared pool of MAX_PARALLEL_STEPS threads.
- Just before a step runs, templates are filled, the arguments are validated again and the policy is decided again
  with the owner's current role. A high-impact step waits for approval of the exact filled-in payload.
- Only read-tier steps are retried, and only after transient errors. Actions are never repeated automatically, not
  even after a crash.
"""
from __future__ import annotations

import hmac
import json
import logging
import queue
import threading
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ValidationError

from agentos.privacy import SUMMARY_CHARS, excerpt
from agentos.audit import AuditLog
from agentos.catalog import Catalog, ToolSpec
from agentos.db import Database, utc_now
from agentos.governance import Decision, Policy, RiskTier
from agentos.orchestration import approvals as ap
from agentos.orchestration.unattended import REFUSED as REFUSED_UNATTENDED
from agentos.orchestration.unattended import allowed_tools, permits
from agentos.orchestration.approvals import ApprovalError, ApprovalService, ApprovalView, payload_hash
from agentos.orchestration.idempotency import DONE as ATTEMPT_DONE
from agentos.orchestration.idempotency import FAILED as ATTEMPT_FAILED
from agentos.orchestration.idempotency import RECOVERED as ATTEMPT_RECOVERED
from agentos.orchestration.idempotency import SUCCEEDED as ATTEMPT_SUCCEEDED
from agentos.orchestration.idempotency import UNCERTAIN as ATTEMPT_UNCERTAIN
from agentos.orchestration.idempotency import ActionLedger, AttemptView, action_key
from agentos.memory.pipelines.episodic import project_run
from agentos.memory.router import OwnAddresses, no_addresses
from agentos.memory_store import MemoryStore
from agentos.secret_scan import redact_secrets
from agentos.orchestration.plan import PlanDraft, PlanStepDraft, ValidatedStep, validate_plan
from agentos.orchestration.planner import LlmUnavailable, PlanningError, PlanningService, RunView, StepView
from agentos.orchestration.reasoning import ReasonerFactory, ReasoningInput, ReasoningRequest
from agentos.orchestration.replanning import (CompletedStep, FailedStep, ReplanInvalid, ReplanRequest, ReplannerFactory,
                                            ReplanView)
from agentos.orchestration.resources import ResourceLedger, ResourceLimit
from agentos.orchestration.report import build_report, final_status
from agentos.orchestration.states import ALLOWED, TERMINAL, RunStatus
from agentos.orchestration.templates import TemplateError, required_fields, resolve
from agentos.orchestration.workers import (SpecializedWorker, WorkerOutputError, WorkerRegistry, WorkerSelectionError,
                                           WorkerToolError)
from agentos.profiles import Profile, ProfileStore
from agentos.tools.base import CONNECTOR_LABELS, ToolContext, ToolError, ToolRegistry
from agentos.tools.results import ToolResultInvalid, validate_tool_result

MAX_PARALLEL_STEPS = 4
RETRY_DELAYS_S = (1.0, 3.0)
POLL_S = 0.2
SWEEP_INTERVAL_S = 30
SUPERVISOR = "supervisor"

PENDING, RUNNING, RETRYING, AWAITING = "pending", "running", "retrying", "awaiting_approval"
APPROVED, EXECUTING, SUCCEEDED, FAILED = "approved", "executing", "succeeded", "failed"
SKIPPED, REJECTED, EXPIRED, CANCELLED = "skipped", "rejected", "expired", "cancelled"
ENDED_BADLY = frozenset({FAILED, SKIPPED, REJECTED, EXPIRED, CANCELLED})
IN_PROGRESS = frozenset({RUNNING, RETRYING, EXECUTING})
CANCELLABLE = frozenset({RunStatus.CLARIFYING, RunStatus.PLAN_READY, RunStatus.QUEUED, RunStatus.RUNNING,
                         RunStatus.WAITING_FOR_APPROVAL, RunStatus.RETRYING})
UNFINISHED = (RunStatus.RUNNING.value, RunStatus.RETRYING.value, RunStatus.WAITING_FOR_APPROVAL.value)
DECISIONS = frozenset({"approve", "reject", "edit"})

INTERRUPTED_ACTION = ("AgentOS closed while this action was running. It was not repeated, because it may already "
                      "have taken effect; check the app before trying again.")
INTERNAL_STEP = "This step stopped because of an unexpected error. Details are in the backend log."
MAX_REPLAN_ATTEMPTS = 1
MAX_REPLAN_STEPS = 4
MAX_PLAN_STEPS = 12
REPLAN_OUTPUT_PREVIEW_CHARS = 1_000
REPLAN_TOTAL_OUTPUT_CHARS = 6_000
ELIGIBLE_REPLAN_ERRORS = frozenset({"failed", "not_found", "validation"})
READ_RETRY_ERRORS = frozenset({"not_connected", "transient"})
EPISODE_GOAL_CHARS = 200
EPISODE_ACTIONS = 6
# An action may be retried after these, but only through a fresh approval and an idempotency check first.
ACTION_RETRY_ERRORS = frozenset({"not_connected", "transient", "verification_failed", "interrupted",
                                 "limit_exceeded:active_time"})

log = logging.getLogger("agentos.executor")


class StepFailure(Exception):
    def __init__(self, error_class: str, message: str, status: str = FAILED,
                 metadata: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.error_class = error_class
        self.message = message
        self.status = status
        self.metadata = metadata or {}


@dataclass(frozen=True)
class StepContext:
    run: RunView
    step: StepView
    owner: Profile

    @property
    def actor(self) -> str:
        return f"agent:{self.step.agent}"


def _local_time() -> str:
    return datetime.now().astimezone().isoformat(timespec="minutes")


EXTERNAL_REF_FIELDS = ("message_id", "event_id", "ts", "number", "draft_id", "item_id", "to", "recycled")


def _external_ref(output: Any) -> str | None:
    """The provider's identifier for an effect (message ID, event ID, Slack ts, issue number...), if the output has one."""
    if not isinstance(output, dict):
        return None
    for field in EXTERNAL_REF_FIELDS:
        value = output.get(field)
        if value not in (None, ""):
            return str(value)[:200]
    return None


def _actor(profile: Profile) -> str:
    return f"profile:{profile.profile_id}"


def _validation_text(exc: ValidationError) -> str:
    parts = [f"{'.'.join(str(p) for p in e['loc']) or 'arguments'}: {e['msg']}" for e in exc.errors()[:3]]
    return "Invalid arguments: " + "; ".join(parts) + "."


def _may_act(profile: Profile, run: RunView) -> bool:
    return profile.role.can_run_tools and (run.profile_id == profile.profile_id or profile.role.can_manage)


class ExecutionEngine:
    def __init__(self, db: Database, audit: AuditLog, catalog: Catalog, policy: Policy, registry: ToolRegistry,
                 approvals: ApprovalService, profiles: ProfileStore, planning: PlanningService,
                 reasoner_factory: ReasonerFactory, *, synchronous: bool = False,
                 retry_delays: tuple[float, ...] = RETRY_DELAYS_S, max_parallel: int = MAX_PARALLEL_STEPS,
                 worker_registry: WorkerRegistry | None = None, replanner_factory: ReplannerFactory | None = None,
                 max_replans: int = MAX_REPLAN_ATTEMPTS, resources: ResourceLedger | None = None,
                 max_active_runs: int = 3, own_addresses: OwnAddresses = no_addresses) -> None:
        self.db = db
        self.own_addresses = own_addresses  # the person's own mailbox: "You" in graph memory, never someone else
        self.audit = audit
        self.catalog = catalog
        self.policy = policy
        self.registry = registry
        self.approvals = approvals
        self.profiles = profiles
        self.planning = planning
        self.reasoner_factory = reasoner_factory
        # Indirection preserves tests and integrations that replace reasoner_factory after engine construction.
        self.worker_registry = worker_registry or WorkerRegistry(lambda: self.reasoner_factory())
        self.replanner_factory = replanner_factory
        self.max_replans = max_replans
        self.resources = resources or ResourceLedger(db, audit)
        self.ledger = ActionLedger(db)  # W05-B: every real attempt at a side effect, so none is ever repeated
        self.max_active_runs = max_active_runs
        self.synchronous = synchronous  # tests: start/decide return once the run has gone as far as it can
        self.retry_delays = retry_delays
        self._lock = threading.RLock()  # every run-status decision happens under this lock
        self._active: set[str] = set()  # runs that have a coordinator right now
        self._pool = ThreadPoolExecutor(max_workers=max_parallel, thread_name_prefix="agentos-step")
        self._stop = threading.Event()
        self._sweeper: threading.Thread | None = None

    # ---- public API -------------------------------------------------------------------------------------------

    def missing_connectors(self, run: RunView) -> list[str]:
        ready = self.registry.ready_connectors()
        needed = {spec.connector for step in run.steps if step.tool and (spec := self.catalog.get(step.tool))}
        return sorted(needed - ready)

    def start(self, profile: Profile, run_id: str) -> RunView:
        with self._lock:
            run = self._require_run(run_id)
            if not _may_act(profile, run):
                raise PlanningError("forbidden", "Only the person who planned this run, or an Admin, can run it.")
            if run.status is not RunStatus.PLAN_READY:
                raise PlanningError("conflict", f"Only a plan that is ready can be run; this run is {run.status}.")
            missing = self.missing_connectors(run)
            if missing:
                names = ", ".join(CONNECTOR_LABELS.get(m, m) for m in missing)
                raise PlanningError("not_connected", f"Connect {names} in Integrations, then run the plan.")
            with self.db.transaction():
                active = self._active_run_count()
                if active >= self.max_active_runs:
                    now = utc_now()
                    self.db.execute("UPDATE runs SET queue_requested_at = ? WHERE run_id = ?", (now, run_id))
                    self.planning.move(run_id, RunStatus.QUEUED, _actor(profile))
                    self.audit.append("resource.admission_queued", actor=_actor(profile), run_id=run_id,
                                      payload={"active_runs": active, "max_active_runs": self.max_active_runs})
                    return self._require_run(run_id)
                self.db.execute("UPDATE runs SET started_at = ?, queue_requested_at = NULL WHERE run_id = ?",
                                (utc_now(), run_id))
                self.resources.start_active(run_id)
                self.audit.append("run.started", actor=_actor(profile), run_id=run_id, profile_id=profile.profile_id,
                                  payload={"steps": len(run.steps)})
                self.planning.move(run_id, RunStatus.RUNNING, _actor(profile))
        self._launch(run_id)
        return self._require_run(run_id)

    def admit_queued(self) -> None:
        """Apply a changed admission cap or recover queued work after startup."""
        self._admit_queued()

    def _active_run_count(self) -> int:
        row = self.db.query_one("SELECT COUNT(*) AS count FROM runs WHERE status IN ('RUNNING','RETRYING','WAITING_FOR_APPROVAL')")
        return int(row["count"] if row else 0)

    def _admit_queued(self) -> None:
        admitted: list[str] = []
        with self._lock, self.db.transaction():
            capacity = max(0, self.max_active_runs - self._active_run_count())
            if not capacity:
                return
            rows = self.db.query("SELECT run_id FROM runs WHERE status = 'QUEUED' ORDER BY queue_requested_at, created_at",)
            for row in rows[:capacity]:
                run_id = row["run_id"]
                self.db.execute("UPDATE runs SET started_at = ?, queue_requested_at = NULL WHERE run_id = ?",
                                (utc_now(), run_id))
                self.resources.start_active(run_id)
                self.planning.move(run_id, RunStatus.RUNNING, SUPERVISOR)
                self.audit.append("resource.admission_started", actor=SUPERVISOR, run_id=run_id,
                                  payload={"active_runs": self._active_run_count(),
                                           "max_active_runs": self.max_active_runs})
                admitted.append(run_id)
        for run_id in admitted:
            self._launch(run_id)

    def retry_step(self, profile: Profile, run_id: str, step_key: str) -> RunView:
        with self._lock, self.db.transaction() as conn:
            run = self._require_run(run_id)
            if not _may_act(profile, run):
                raise PlanningError("forbidden", "Only the run owner or an Admin can retry a step.")
            step = next((item for item in run.steps if item.key == step_key), None)
            if step is None:
                raise PlanningError("not_found", "No such step in this run.")
            spec = self.catalog.get(step.tool) if step.tool else None
            is_read = step.risk_tier == RiskTier.READ and self._repeatable(step)
            allowed_errors = READ_RETRY_ERRORS if is_read else ACTION_RETRY_ERRORS
            if (run.status not in {RunStatus.FAILED, RunStatus.PARTIALLY_SUCCEEDED, RunStatus.RUNNING,
                                   RunStatus.WAITING_FOR_APPROVAL, RunStatus.RETRYING}
                    or spec is None or step.status != FAILED or step.superseded_by is not None
                    or (step.error or {}).get("class") not in allowed_errors):
                raise PlanningError("conflict", "Only a failed, reconnectable or unconfirmed step in an uncancelled run "
                                                "can be retried.")
            if not self.registry.connector_state(spec.connector).ready:
                raise PlanningError("not_connected", f"Connect {CONNECTOR_LABELS[spec.connector]} before retrying.")
            if not is_read:  # an action is retried only through a brand-new approval of its exact payload
                self.approvals.retire_step(run_id, step_key, "The action is being retried; it needs a new decision.")
            restored = {step_key}
            while True:
                children = {s.key for s in run.steps if s.status == SKIPPED and (s.error or {}).get("class") == "skipped"
                            and restored.intersection(s.depends_on)} - restored
                if not children:
                    break
                restored.update(children)
            for item in run.steps:
                if item.key in restored:
                    conn.execute("UPDATE plan_steps SET status=?, summary=NULL, error_json=NULL, started_at=NULL,"
                                 " finished_at=NULL, requires_approval=? WHERE run_id=? AND step_key=?",
                                 (PENDING, item.requires_approval or not self._repeatable(item), run_id, item.key))
            conn.execute("UPDATE runs SET finished_at=NULL, final_report_json=NULL WHERE run_id=?", (run_id,))
            if run.status is not RunStatus.RUNNING:
                self.planning.move(run_id, RunStatus.RUNNING, _actor(profile))
            self.resources.start_active(run_id)
            self.audit.append("step.retried", actor=_actor(profile), run_id=run_id, profile_id=profile.profile_id,
                              payload={"step": step_key, "requeued": sorted(restored),
                                       "fresh_approval_required": not is_read})
        self._launch(run_id)
        return self._require_run(run_id)

    def request_again(self, profile: Profile, approval_id: str) -> ApprovalView:
        """Ask again for an expired action with exactly the same payload: a new request ID and expiry, linked to the
        old one. It still needs the native confirmation to be approved; nothing runs until then."""
        with self._lock, self.db.transaction() as conn:
            old = self.approvals.get(approval_id)
            if old is None:
                raise ApprovalError("not_found", "No such approval request.")
            run = self._require_run(old.run_id)
            if not _may_act(profile, run):
                raise ApprovalError("forbidden", "Only the run owner or an Admin can ask again.")
            step = next((s for s in run.steps if s.key == old.step_key), None)
            if (old.status != ap.EXPIRED or step is None or step.status != EXPIRED or step.superseded_by is not None
                    or run.status is RunStatus.CANCELLED or not old.intact):
                raise ApprovalError("conflict", "Only an expired request whose action never ran can be asked again.")
            newer = self.db.query_one("SELECT 1 FROM approvals WHERE reissued_from = ?", (approval_id,))
            if newer is not None:
                raise ApprovalError("conflict", "This request was already asked again.")
            fresh = self.approvals.request(old.run_id, old.step_key, old.payload, actor=_actor(profile),
                                           reissued_from=approval_id)
            conn.execute("UPDATE plan_steps SET status=?, summary=?, error_json=NULL, finished_at=NULL"
                         " WHERE run_id=? AND step_key=?", (AWAITING, "Waiting for your approval (asked again).",
                                                            old.run_id, old.step_key))
            conn.execute("UPDATE runs SET finished_at=NULL, final_report_json=NULL WHERE run_id=?", (old.run_id,))
            if run.status in TERMINAL:
                self.planning.move(old.run_id, RunStatus.RUNNING, _actor(profile))
            self.audit.append("approval.reissued", actor=_actor(profile), run_id=old.run_id,
                              profile_id=profile.profile_id, payload={
                                  "old_approval_id": approval_id, "approval_id": fresh.approval_id,
                                  "step": old.step_key, "payload_hash": fresh.payload_hash})
        self._launch(old.run_id)
        return fresh

    def action_attempts(self, run_id: str) -> list[dict[str, Any]]:
        """Recorded attempts at side effects in a run (identifiers and statuses only)."""
        return [attempt.to_dict() for attempt in self.ledger.for_run(run_id)]

    def cancel(self, profile: Profile, run_id: str) -> RunView:
        with self._lock:
            run = self._require_run(run_id)
            if not _may_act(profile, run):
                raise PlanningError("forbidden", "Only the person who started this run, or an Admin, can cancel it.")
            if run.status not in CANCELLABLE:
                raise PlanningError("conflict", f"This run is {run.status} and can no longer be cancelled.")
            self.resources.pause_active(run_id)
            with self.db.transaction():
                self.approvals.invalidate_run(run_id, "The run was cancelled.")
                replans = self.db.query("SELECT attempt_id FROM replans WHERE run_id = ? AND status IN ('running', 'accepted')",
                                        (run_id,))
                self.db.execute("UPDATE replans SET status = 'cancelled', finished_at = ? "
                                "WHERE run_id = ? AND status IN ('running', 'accepted')", (utc_now(), run_id))
                for replan in replans:
                    self.audit.append("replan.cancelled", actor=_actor(profile), run_id=run_id,
                                      payload={"attempt_id": replan["attempt_id"]})
                for step in run.steps:
                    if step.status in (PENDING, AWAITING, APPROVED):
                        self._finish_step(run_id, step, CANCELLED, error=("cancelled", "The run was cancelled."))
                self.audit.append("run.cancelled", actor=_actor(profile), run_id=run_id,
                                  profile_id=profile.profile_id)
                self.planning.move(run_id, RunStatus.CANCELLED, _actor(profile))
        self._launch(run_id)  # writes the final report once any step already in progress has finished
        return self._require_run(run_id)

    def decide(self, profile: Profile, approval_id: str, decision: str, quoted_hash: str, *, confirmed: bool = False,
               reason: str | None = None, edited_args: dict[str, Any] | None = None) -> ApprovalView:
        """approve (needs confirmed=True, set only after the desktop app's own confirmation dialog), reject, or
        edit (which replaces the request with a new one for the edited payload)."""
        if decision not in DECISIONS:
            raise ApprovalError("validation", "The decision must be approve, reject or edit.")
        self.expire_and_resume()
        to_launch: list[str] = []
        try:
            with self._lock:
                return self._decide(profile, approval_id, decision, quoted_hash, confirmed, reason, edited_args,
                                    to_launch)
        finally:
            for run_id in to_launch:
                self._launch(run_id)

    def expire_and_resume(self) -> int:
        """Expire approval requests past their deadline; the actions they cover are never run."""
        to_launch: set[str] = set()
        with self._lock:
            due = self.approvals.due_for_expiry()
            for approval in due:
                with self.db.transaction():
                    if not self.approvals.close(approval.approval_id, ap.EXPIRED, reason="No decision in time."):
                        continue
                    step = self._step(approval.run_id, approval.step_key)
                    if step is not None and step.status == AWAITING:
                        self._finish_step(approval.run_id, step, EXPIRED,
                                          error=("expired", "The approval request expired, so the action was not run."))
                to_launch.add(approval.run_id)
        for run_id in to_launch:
            self._launch(run_id)
        return len(due)

    def resume_interrupted(self) -> int:
        """At start-up, continue runs a shutdown interrupted. Reads are repeated; actions are not."""
        interrupted = self.ledger.mark_interrupted()  # an action cut off mid-call may have happened: uncertain
        if interrupted:
            self.audit.append("action.interrupted", actor=SUPERVISOR, payload={"attempts": interrupted})
        rows = self.db.query(f"SELECT run_id FROM runs WHERE status IN ({','.join('?' * len(UNFINISHED))})",
                             UNFINISHED)
        for row in rows:
            run_id = row["run_id"]
            with self._lock:
                run = self._require_run(run_id)
                for step in run.steps:
                    self._recover_step(run_id, step)
                if run.status in (RunStatus.RUNNING, RunStatus.RETRYING):
                    self.resources.start_active(run_id)
                if run.status is RunStatus.RETRYING:
                    self.planning.move(run_id, RunStatus.RUNNING, SUPERVISOR)
            for replan in self.db.query("SELECT attempt_id FROM replans WHERE run_id = ? AND status = 'running'",
                                        (run_id,)):
                self.audit.append("replan.resumed", actor=SUPERVISOR, run_id=run_id,
                                  payload={"attempt_id": replan["attempt_id"]})
            self.audit.append("run.resumed", actor=SUPERVISOR, run_id=run_id)
            self._launch(run_id)
        self._admit_queued()
        return len(rows)

    def start_background(self) -> None:
        """Expire overdue approval requests every SWEEP_INTERVAL_S seconds (not used in synchronous mode)."""
        if self.synchronous or self._sweeper is not None:
            return

        def sweep() -> None:
            while not self._stop.wait(SWEEP_INTERVAL_S):
                try:
                    self.expire_and_resume()
                except Exception:  # the sweeper must keep running
                    log.exception("Approval expiry sweep failed")

        self._sweeper = threading.Thread(target=sweep, name="agentos-approval-expiry", daemon=True)
        self._sweeper.start()

    def shutdown(self) -> None:
        self._stop.set()
        for row in self.db.query("SELECT run_id FROM runs WHERE status IN ('RUNNING','RETRYING')"):
            self.resources.pause_active(row["run_id"])
        self._pool.shutdown(wait=False, cancel_futures=True)

    # ---- decisions --------------------------------------------------------------------------------------------

    def _decide(self, profile: Profile, approval_id: str, decision: str, quoted_hash: str, confirmed: bool,
                reason: str | None, edited_args: dict[str, Any] | None, to_launch: list[str]) -> ApprovalView:
        approval = self.approvals.get(approval_id)
        if approval is None:
            raise ApprovalError("not_found", "No approval request with that ID.")
        run = self._require_run(approval.run_id)
        if not _may_act(profile, run):
            raise ApprovalError("forbidden", "Only the person who started this run, or an Admin, can decide.")
        if approval.status == ap.EXPIRED:
            raise ApprovalError("expired", "This request expired before a decision, so nothing was run.")
        if approval.status != ap.PENDING:
            raise ApprovalError("conflict", f"This request is already {approval.status} and cannot be decided again.")
        if not hmac.compare_digest(quoted_hash.encode(), approval.payload_hash.encode()):
            raise ApprovalError("conflict", "The action changed since it was shown. Review it again before deciding.")
        step = self._step(run.run_id, approval.step_key)
        self._refuse_if_unusable(run, approval, step, to_launch)
        if decision == "edit":
            return self._edit(profile, run, approval, edited_args)
        with self.db.transaction():  # the approval and its step change together or not at all
            if decision == "reject":
                note = (reason or "").strip()[:500] or None
                self.approvals.close(approval_id, ap.REJECTED, by=profile.profile_id, reason=note)
                self._finish_step(run.run_id, step, REJECTED, error=("rejected", note or "Rejected by the reviewer."))
            else:
                if not confirmed:
                    raise ApprovalError("confirmation_required",
                                        "Confirm this action in the AgentOS dialog to approve it.")
                self.approvals.close(approval_id, ap.APPROVED, by=profile.profile_id)
                if not self._set_step(run.run_id, approval.step_key, APPROVED, only_from=(AWAITING,),
                                      summary="Approved; running now."):
                    raise ApprovalError("conflict", "This action is no longer waiting for approval.")
        to_launch.append(run.run_id)
        decided = self.approvals.get(approval_id)
        if decided is None:
            raise ApprovalError("not_found", "The approval request disappeared.")
        return decided

    def _refuse_if_unusable(self, run: RunView, approval: ApprovalView, step: StepView | None,
                            to_launch: list[str]) -> None:
        """Close a request that can no longer be approved (expired, run over, payload changed) and say why."""
        step_end: tuple[str, tuple[str, str]] | None
        if self.approvals.is_expired(approval):
            closing, error_class = ap.EXPIRED, "expired"
            message = "This request expired before a decision, so nothing was run."
            step_end = (EXPIRED, ("expired", "The approval request expired, so the action was not run."))
        elif run.status in TERMINAL:
            closing, error_class = ap.INVALIDATED, "conflict"
            message = "This run has already ended, so the action will not run."
            step_end = None
        elif not approval.intact or step is None or step.status != AWAITING:
            closing, error_class = ap.INVALIDATED, "conflict"
            message = "The stored action no longer matches what was requested. It was blocked."
            step_end = (FAILED, ("integrity", "The stored action was changed after it was requested, so it was blocked."))
        else:
            return
        with self.db.transaction():
            self.approvals.close(approval.approval_id, closing, reason=message)
            if step is not None and step.status == AWAITING and step_end is not None:
                self._finish_step(run.run_id, step, step_end[0], error=step_end[1])
        to_launch.append(run.run_id)
        raise ApprovalError(error_class, message)

    def _edit(self, profile: Profile, run: RunView, approval: ApprovalView,
              edited_args: dict[str, Any] | None) -> ApprovalView:
        spec = self.catalog.get(approval.tool)
        if spec is None:
            raise ApprovalError("conflict", "This action's tool is no longer available.")
        if not isinstance(edited_args, dict):
            raise ApprovalError("validation", "Send the edited arguments.")
        try:
            args = spec.args_model.model_validate(edited_args)
        except ValidationError as exc:
            raise ApprovalError("validation", _validation_text(exc)) from exc
        owner = self.profiles.get(run.profile_id)
        decision = self.policy.decide(owner.role, spec.name, spec.risk) if owner else None
        if decision is None or not decision.allowed:
            raise ApprovalError("forbidden", decision.reason if decision else "The run's owner no longer exists.")
        payload = {**approval.payload, "args": args.model_dump(mode="json")}
        if payload_hash(payload) == approval.payload_hash:
            raise ApprovalError("validation", "Nothing was changed.")
        with self.db.transaction():  # never leave the step waiting with no open request
            self.approvals.close(approval.approval_id, ap.INVALIDATED, by=profile.profile_id,
                                 reason="Edited; replaced by a new request.")
            return self.approvals.request(run.run_id, approval.step_key, payload, edited_from=approval.approval_id,
                                          actor=_actor(profile))

    # ---- coordinator ------------------------------------------------------------------------------------------

    def _launch(self, run_id: str) -> None:
        with self._lock:
            if run_id in self._active:
                return  # the run's coordinator picks up the change on its next pass
            self._active.add(run_id)
        if self.synchronous:
            self._drive(run_id)
        else:
            threading.Thread(target=self._drive, args=(run_id,), name=f"agentos-run-{run_id[:8]}", daemon=True).start()

    def _drive(self, run_id: str) -> None:
        in_flight: dict[Future[None], str] = {}
        try:
            while True:
                with self._lock:
                    if self._stop.is_set():
                        self._active.discard(run_id)  # on shutdown the run stays resumable
                        return
                    finished = self._advance(run_id, in_flight)
                    if finished:
                        self._active.discard(run_id)
                if finished:
                    # Admit only after the outer coordinator releases its lock; synchronous nested drives must not
                    # block their own workers behind that lock.
                    self._admit_queued()
                    return
                wait(list(in_flight), timeout=POLL_S, return_when=FIRST_COMPLETED)
                for future in [f for f in in_flight if f.done()]:
                    in_flight.pop(future)
        except Exception:
            with self._lock:
                self._active.discard(run_id)
                if self._stop.is_set():
                    return  # shutting down: resume_interrupted continues the run at the next start
                log.exception("The coordinator for run %s stopped unexpectedly", run_id)
                self._abort(run_id)

    def _advance(self, run_id: str, in_flight: dict[Future[None], str]) -> bool:
        """Start every step that can start. Returns True when this coordinator has nothing left to do."""
        run = self._require_run(run_id)
        if run.status in TERMINAL:
            if in_flight:
                return False
            if run.finished_at is None:
                self._finalize(run_id, run.status)
            return True
        if run.resources and run.resources.limit_reason:
            if in_flight:
                return False
            if run.finished_at is None:
                self._finalize(run_id, final_status(run.steps))
            return True
        try:
            self.resources.check(run_id)
        except ResourceLimit as exc:
            self._limit_run(run_id, exc)
            run = self._require_run(run_id)
        if any(key.startswith("replan:") for key in in_flight.values()):
            return False  # normal dispatch is paused while one recovery proposal is being produced
        if not in_flight and self._maybe_replan(run_id, in_flight):
            return False
        run = self._require_run(run_id)
        active_steps = tuple(step for step in run.steps if step.superseded_by is None)
        status_of = {s.key: s.status for s in active_steps}
        for step in active_steps:  # a wait with no open request could never end: ask again
            if step.status == AWAITING and self.approvals.pending_for_step(run_id, step.key) is None:
                self._set_step(run_id, step.key, PENDING, summary="Approval will be requested again.")
                status_of[step.key] = PENDING
        self._skip_blocked(run_id, active_steps, status_of)
        for step in active_steps:
            current = status_of[step.key]
            if current == PENDING and all(status_of.get(d) == SUCCEEDED for d in step.depends_on):
                status_of[step.key] = self._claim(run_id, step, RUNNING)
                in_flight[self._pool.submit(self._run_step, run_id, step.key)] = step.key
            elif current == APPROVED:
                status_of[step.key] = self._claim(run_id, step, EXECUTING)
                in_flight[self._pool.submit(self._execute_approved, run_id, step.key)] = step.key
        if in_flight:
            self._goto(run_id, RunStatus.RETRYING if RETRYING in status_of.values() else RunStatus.RUNNING)
            return False
        if AWAITING in status_of.values():
            self._goto(run_id, RunStatus.WAITING_FOR_APPROVAL)
            return True
        for step in active_steps:  # nothing in flight: anything still open can never finish
            state = status_of[step.key]
            if state in IN_PROGRESS or state == PENDING:
                self._finish_step(run_id, step, FAILED if state in IN_PROGRESS else SKIPPED,
                                  error=("interrupted", "This step could not finish."))
        self._finalize(run_id, final_status(self._require_run(run_id).steps))
        return True

    def _maybe_replan(self, run_id: str, in_flight: dict[Future[None], str]) -> bool:
        """Queue at most one coordinator-owned recovery attempt; return True while normal dispatch must pause."""
        if self.replanner_factory is None or self._require_run(run_id).resources.limit_reason:
            return False
        self._refresh_replans(run_id)
        records = self._list_replans(run_id)
        running = next((record for record in records if record.status == "running"), None)
        if running is not None:  # also resumes a provider attempt interrupted by process shutdown
            self._queue_replan(run_id, running.attempt_id, in_flight)
            return True
        eligible = self._eligible_replan(self._require_run(run_id))
        if eligible is None:
            return False
        if len(records) >= self.max_replans:
            if records:
                self._exhaust_replan(records[-1])
            return False
        trigger, affected, allowed = eligible
        attempt_id = uuid.uuid4().hex
        now = utc_now()
        reason = f"{trigger.key} failed with {(trigger.error or {}).get('class', 'failed')}; bounded recovery was requested."
        self.db.execute("""INSERT INTO replans(attempt_id,run_id,attempt,trigger_step_key,status,reason,
                           affected_keys_json,allowed_keys_json,replacement_keys_json,created_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?)""",
                        (attempt_id, run_id, len(records) + 1, trigger.key, "running", reason,
                         json.dumps(list(affected)), json.dumps(list(allowed)), "[]", now))
        self.resources.record_replan(run_id)
        self.audit.append("replan.created", actor=SUPERVISOR, run_id=run_id, payload={
            "attempt_id": attempt_id, "attempt": len(records) + 1, "trigger_step": trigger.key,
            "error_class": (trigger.error or {}).get("class"), "affected_keys": list(affected),
            "allowed_keys": list(allowed)})
        self._queue_replan(run_id, attempt_id, in_flight)
        return True

    def _queue_replan(self, run_id: str, attempt_id: str, in_flight: dict[Future[None], str]) -> None:
        in_flight[self._pool.submit(self._replan_attempt, run_id, attempt_id)] = f"replan:{attempt_id}"
        self._goto(run_id, RunStatus.RETRYING)

    def _eligible_replan(self, run: RunView) -> tuple[StepView, tuple[str, ...], tuple[str, ...]] | None:
        if any(step.status in (AWAITING, APPROVED) and step.superseded_by is None for step in run.steps):
            return None  # never change a graph while an exact-payload approval is open
        for step in run.steps:
            error = step.error or {}
            if (step.status != FAILED or step.tool is None or step.superseded_by is not None
                    or step.replan_id is not None or not self._repeatable(step)
                    or error.get("class") not in ELIGIBLE_REPLAN_ERRORS):
                continue
            affected = self._affected_keys(run, step.key)
            if not self._safe_affected(run, affected):
                continue
            allowed = self._replacement_keys(run)
            if allowed:
                return step, affected, allowed
        return None

    def _affected_keys(self, run: RunView, trigger: str) -> tuple[str, ...]:
        affected = {trigger}
        while True:
            children = {step.key for step in run.steps
                        if step.key not in affected and affected.intersection(step.depends_on)}
            if not children:
                return tuple(step.key for step in run.steps if step.key in affected)
            affected.update(children)

    def _safe_affected(self, run: RunView, affected: tuple[str, ...]) -> bool:
        for step in run.steps:
            if step.key not in affected:
                continue
            if step.status == SUCCEEDED or step.status in (AWAITING, APPROVED, CANCELLED, REJECTED, EXPIRED):
                return False
            if step.status in IN_PROGRESS:
                return False
            if step.status == FAILED and not self._repeatable(step):
                return False  # a failed write/action may have had an effect and is never replaced automatically
        return True

    def _replacement_keys(self, run: RunView) -> tuple[str, ...]:
        capacity = min(MAX_REPLAN_STEPS, MAX_PLAN_STEPS - len(run.steps))
        used = {step.key for step in run.steps}
        return tuple(f"S{number}" for number in range(1, 100)
                     if f"S{number}" not in used)[:max(0, capacity)]

    def _replan_attempt(self, run_id: str, attempt_id: str) -> None:
        record = self._get_replan(run_id, attempt_id)
        run = self._require_run(run_id)
        if record is None or record.status != "running" or run.status in TERMINAL:
            return
        request = self._replan_request(run, record)
        try:
            candidate = self._run_with_deadline(run_id, lambda: self.replanner_factory().replan(request))
            self.resources.check(run_id)
            if not isinstance(candidate, PlanDraft):
                raise ReplanInvalid(("result: provider returned no usable replacement plan",))
            run = self._require_run(run_id)
            replacements = self._validate_replan(run, record, candidate)
        except ResourceLimit as exc:
            self._reject_replan(run_id, attempt_id, "failed", (exc.message,))
            self._limit_run(run_id, exc)
            return
        except ReplanInvalid as exc:
            self._reject_replan(run_id, attempt_id, "validation_failed", exc.errors)
            return
        except LlmUnavailable as exc:
            self._reject_replan(run_id, attempt_id, "failed", (str(exc),))
            return
        except Exception:
            log.exception("Recovery planning failed unexpectedly for run %s", run_id)
            self._reject_replan(run_id, attempt_id, "failed", (INTERNAL_STEP,))
            return
        self._apply_replan(run_id, record, replacements)

    def _replan_request(self, run: RunView, record: ReplanView) -> ReplanRequest:
        trigger = next(step for step in run.steps if step.key == record.trigger_step_key)
        error = trigger.error or {}
        failed = FailedStep(trigger.key, trigger.title, trigger.tool or "", str(error.get("class", "failed")),
                            str(error.get("message", "Step failed"))[:1_000],
                            tuple(str(item)[:300] for item in error.get("details", [])[:6]))
        remaining = REPLAN_TOTAL_OUTPUT_CHARS
        completed: list[CompletedStep] = []
        for step in run.steps:
            if step.status != SUCCEEDED or step.superseded_by is not None:
                continue
            preview = json.dumps(step.output, ensure_ascii=False, default=str)[:REPLAN_OUTPUT_PREVIEW_CHARS]
            preview = preview[:remaining]
            if len(preview) < len(json.dumps(step.output, ensure_ascii=False, default=str)):
                preview += " [truncated]"
            completed.append(CompletedStep(step.key, step.title, preview))
            remaining = max(0, remaining - len(preview))
        current = tuple(PlanStepDraft(key=step.key, title=step.title, agent=step.agent, tool=step.tool,
                                      args=dict(step.args), depends_on=list(step.depends_on),
                                      expected_outcome=step.expected_outcome) for step in run.steps)
        successful = tuple(step.key for step in run.steps if step.status == SUCCEEDED and step.superseded_by is None)
        return ReplanRequest(run.goal_text, run.interpretation, current, tuple(completed), failed, successful,
                             record.affected_keys, record.allowed_keys, tuple(self.catalog), _local_time(),
                             run_id=run.run_id)

    def _validate_replan(self, run: RunView, record: ReplanView, candidate: PlanDraft) -> tuple[ValidatedStep, ...]:
        errors: list[str] = []
        if candidate.needs_clarification:
            errors.append("A replan cannot request clarification.")
        if not candidate.steps:
            errors.append("A replan must contain at least one replacement step.")
        if len(candidate.steps) > len(record.allowed_keys):
            errors.append("A replan contains more steps than its bounded allowance.")
        keys = [step.key for step in candidate.steps]
        if any(key not in record.allowed_keys for key in keys):
            errors.append("A replan used a step key outside its allowed stable keys.")
        successful = {step.key for step in run.steps if step.status == SUCCEEDED and step.superseded_by is None}
        allowed_dependencies = successful | set(keys)
        for step in candidate.steps:
            unknown = set(step.depends_on) - allowed_dependencies
            if unknown:
                errors.append(f"{step.key}: replacement dependencies are not successful or replacement steps.")
        original = [PlanStepDraft(key=step.key, title=step.title, agent=step.agent, tool=step.tool,
                                  args=dict(step.args), depends_on=list(step.depends_on),
                                  expected_outcome=step.expected_outcome) for step in run.steps]
        owner = self.profiles.get(run.profile_id)
        if owner is None:
            errors.append("The run owner no longer exists.")
            raise ReplanInvalid(tuple(errors))
        combined = PlanDraft(summary=candidate.summary, steps=[*original, *candidate.steps])
        validation = validate_plan(combined, self.catalog, self.policy, owner.role)
        errors.extend(validation.errors)
        allowed = allowed_tools(self.db, run.run_id)
        for step in validation.steps:
            if step.key in keys and not permits(allowed, step.tool, step.risk_tier is RiskTier.READ,
                                                step.requires_approval):
                errors.append(f"{step.key}: {REFUSED_UNATTENDED}")
        if errors:
            raise ReplanInvalid(tuple(errors))
        return tuple(step for step in validation.steps if step.key in keys)

    def _apply_replan(self, run_id: str, record: ReplanView, replacements: tuple[ValidatedStep, ...]) -> None:
        with self._lock:
            run = self._require_run(run_id)
            current = self._get_replan(run_id, record.attempt_id)
            if run.status in TERMINAL or current is None or current.status != "running":
                return  # cancellation/shutdown won the race; no replacement is dispatched
            now = utc_now()
            keys = [step.key for step in replacements]
            with self.db.transaction() as conn:
                for step in run.steps:
                    if step.key not in record.affected_keys:
                        continue
                    conn.execute("UPDATE plan_steps SET superseded_by = ? WHERE run_id = ? AND step_key = ?",
                                 (record.attempt_id, run_id, step.key))
                    if step.status == PENDING:
                        error = {"class": "superseded", "message": f"Replaced by recovery attempt {record.attempt_id}."}
                        conn.execute("UPDATE plan_steps SET status = ?, error_json = ?, finished_at = ? "
                                     "WHERE run_id = ? AND step_key = ?",
                                     (SKIPPED, json.dumps(error), now, run_id, step.key))
                ordinal = len(run.steps)
                for step in replacements:
                    conn.execute("""INSERT INTO plan_steps(run_id,step_key,ordinal,title,agent,tool,args_json,
                                    depends_on_json,expected_outcome,risk_tier,requires_approval,replan_id)
                                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                                 (run_id, step.key, ordinal, step.title, step.agent, step.tool, json.dumps(step.args),
                                  json.dumps(list(step.depends_on)), step.expected_outcome, step.risk_tier.value,
                                  int(step.requires_approval), record.attempt_id))
                    ordinal += 1
                conn.execute("UPDATE replans SET status = 'accepted', replacement_keys_json = ?, error_json = NULL "
                             "WHERE attempt_id = ?", (json.dumps(keys), record.attempt_id))
                conn.execute("UPDATE runs SET final_report_json = NULL, finished_at = NULL WHERE run_id = ?", (run_id,))
            self.audit.append("replan.validated", actor=SUPERVISOR, run_id=run_id, payload={
                "attempt_id": record.attempt_id, "affected_keys": list(record.affected_keys),
                "replacements": [{"key": step.key, "tool": step.tool, "risk_tier": step.risk_tier.value,
                                  "requires_approval": step.requires_approval} for step in replacements]})

    def _reject_replan(self, run_id: str, attempt_id: str, status: str, errors: tuple[str, ...]) -> None:
        safe = tuple(str(error)[:300] for error in errors[:6])
        with self._lock:
            record = self._get_replan(run_id, attempt_id)
            if record is None or record.status != "running":
                return
            now = utc_now()
            exhausted = now if len(self._list_replans(run_id)) >= self.max_replans else None
            self.db.execute("UPDATE replans SET status = ?, error_json = ?, finished_at = ?, exhausted_at = ? "
                            "WHERE attempt_id = ?",
                            (status, json.dumps({"class": status, "details": list(safe)}), now, exhausted, attempt_id))
            event = "replan.validation_failed" if status == "validation_failed" else "replan.failed"
            self.audit.append(event, actor=SUPERVISOR, run_id=run_id,
                              payload={"attempt_id": attempt_id, "errors": list(safe)})
            if exhausted:
                self.audit.append("replan.exhausted", actor=SUPERVISOR, run_id=run_id,
                                  payload={"attempt_id": attempt_id, "attempts": record.attempt, "status": status})

    def _refresh_replans(self, run_id: str) -> None:
        run = self._require_run(run_id)
        status_of = {step.key: step.status for step in run.steps}
        for record in self._list_replans(run_id):
            if record.status != "accepted" or not record.replacement_keys:
                continue
            states = [status_of.get(key) for key in record.replacement_keys]
            if all(state == SUCCEEDED for state in states):
                outcome = "completed"
            elif any(state in ENDED_BADLY for state in states):
                outcome = "failed"
            else:
                continue
            now = utc_now()
            self.db.execute("UPDATE replans SET status = ?, finished_at = ? WHERE attempt_id = ?",
                            (outcome, now, record.attempt_id))
            self.audit.append("replan.completed", actor=SUPERVISOR, run_id=run_id, payload={
                "attempt_id": record.attempt_id, "outcome": outcome,
                "replacement_statuses": {key: status_of.get(key) for key in record.replacement_keys}})
            if outcome == "failed":
                self._exhaust_replan(record)

    def _exhaust_replan(self, record: ReplanView) -> None:
        current = self._get_replan(record.run_id, record.attempt_id)
        if current is None or current.exhausted_at is not None:
            return
        now = utc_now()
        self.db.execute("UPDATE replans SET exhausted_at = ? WHERE attempt_id = ?", (now, record.attempt_id))
        self.audit.append("replan.exhausted", actor=SUPERVISOR, run_id=record.run_id,
                          payload={"attempt_id": record.attempt_id, "attempts": record.attempt, "status": current.status})

    def _get_replan(self, run_id: str, attempt_id: str) -> ReplanView | None:
        row = self.db.query_one("SELECT * FROM replans WHERE run_id = ? AND attempt_id = ?", (run_id, attempt_id))
        return ReplanView.from_row(row) if row is not None else None

    def _list_replans(self, run_id: str) -> tuple[ReplanView, ...]:
        return tuple(ReplanView.from_row(row) for row in
                     self.db.query("SELECT * FROM replans WHERE run_id = ? ORDER BY attempt", (run_id,)))

    def _skip_blocked(self, run_id: str, steps: tuple[StepView, ...], status_of: dict[str, str]) -> None:
        changed = True
        while changed:
            changed = False
            for step in steps:
                if status_of[step.key] != PENDING:
                    continue
                blocker = next((d for d in step.depends_on if status_of.get(d) in ENDED_BADLY), None)
                if blocker is not None:
                    self._finish_step(run_id, step, SKIPPED, error=(
                        "skipped", f"Skipped because {blocker} {status_of[blocker]}."))
                    status_of[step.key] = SKIPPED
                    changed = True

    def _finalize(self, run_id: str, status: RunStatus) -> None:
        run = self._require_run(run_id)
        if run.resources and run.resources.limit_reason and status is RunStatus.SUCCEEDED:
            status = RunStatus.PARTIALLY_SUCCEEDED
        if status is not RunStatus.CANCELLED:
            self._goto(run_id, status)
        run = self._require_run(run_id)
        report = build_report(run, status, self.catalog)
        now = utc_now()
        self.db.execute("UPDATE runs SET final_report_json = ?, finished_at = ?, updated_at = ? WHERE run_id = ?",
                        (json.dumps(report, default=str), now, now, run_id))
        self.audit.append("run.finished", actor=SUPERVISOR, run_id=run_id,
                          payload={"status": status.value, "headline": excerpt(report["headline"], SUMMARY_CHARS),
                                   "counts": report["counts"]})
        if status in (RunStatus.SUCCEEDED, RunStatus.PARTIALLY_SUCCEEDED):
            self._remember_episode(run, status, report)
        self._remember_graph(run_id)

    def _remember_graph(self, run_id: str) -> None:
        """Graph memory: the finished run as a task, with the tools it used and who and what its verified results
        involved. A failure here never affects the run (the next recall retries it)."""
        try:
            project_run(self.db, run_id, own=self.own_addresses())
        except Exception:
            log.exception("Could not add run %s to graph memory", run_id)

    def _remember_episode(self, run: RunView, status: RunStatus, report: dict[str, Any]) -> None:
        """W06: one bounded Episode memory per finished run for its owner: goal, outcome and which actions were done.
        Never outputs, message bodies or secrets. A failure here never affects the run."""
        source = f"episode:{run.run_id}"
        try:
            if self.db.query_one("SELECT 1 FROM memory_items WHERE profile_id = ? AND source = ?",
                                 (run.profile_id, source)) is not None:
                return
            actions = ", ".join(f"{a['tool']} ({a['status']})" for a in report.get("actions", [])[:EPISODE_ACTIONS])
            done = sum(1 for s in run.steps if s.status == SUCCEEDED)
            outcome = "succeeded" if status is RunStatus.SUCCEEDED else "partly succeeded"
            text = (f"Run on {run.created_at[:10]}: “{redact_secrets(run.goal_text)[:EPISODE_GOAL_CHARS]}” {outcome}; "
                    f"{done} of {len(run.steps)} steps done." + (f" Actions: {actions}." if actions else ""))
            item = MemoryStore(self.db).create(run.profile_id, "episode", text, source)
            self.audit.append("memory.episode_created", actor=SUPERVISOR, run_id=run.run_id,
                              profile_id=run.profile_id, payload={"item_id": item.item_id})
        except Exception:
            log.exception("Could not remember run %s as an episode", run.run_id)

    def _abort(self, run_id: str) -> None:
        """An unexpected error stopped the coordinator: withdraw approvals, close open steps, finish honestly."""
        try:
            run = self._require_run(run_id)
            if run.status in TERMINAL:
                return
            self.approvals.invalidate_run(run_id, "The run stopped because of an unexpected error.")
            for step in run.steps:
                if step.status in IN_PROGRESS or step.status in (PENDING, AWAITING, APPROVED):
                    self._finish_step(run_id, step, FAILED if step.status in IN_PROGRESS else SKIPPED,
                                      error=("internal", INTERNAL_STEP))
            now = utc_now()
            open_replans = self.db.query("SELECT attempt_id FROM replans WHERE run_id = ? "
                                         "AND status IN ('running', 'accepted')", (run_id,))
            self.db.execute("UPDATE replans SET status = 'failed', error_json = ?, finished_at = ?, exhausted_at = ? "
                            "WHERE run_id = ? AND status IN ('running', 'accepted')",
                            (json.dumps({"class": "internal", "details": [INTERNAL_STEP]}), now, now, run_id))
            for replan in open_replans:
                self.audit.append("replan.failed", actor=SUPERVISOR, run_id=run_id,
                                  payload={"attempt_id": replan["attempt_id"], "errors": [INTERNAL_STEP]})
                self.audit.append("replan.exhausted", actor=SUPERVISOR, run_id=run_id,
                                  payload={"attempt_id": replan["attempt_id"], "attempts": 1, "status": "failed"})
            self.db.execute("UPDATE runs SET error_class = 'internal', errors_json = ? WHERE run_id = ?",
                            (json.dumps([INTERNAL_STEP]), run_id))
            self._finalize(run_id, final_status(self._require_run(run_id).steps))
        except Exception:
            log.exception("Could not close run %s after an unexpected error", run_id)

    def _goto(self, run_id: str, target: RunStatus) -> None:
        current = self._require_run(run_id).status
        if target in TERMINAL or target is RunStatus.WAITING_FOR_APPROVAL:
            self.resources.pause_active(run_id)
        elif target in (RunStatus.RUNNING, RunStatus.RETRYING) and current in (
                RunStatus.WAITING_FOR_APPROVAL, RunStatus.PLAN_READY, RunStatus.QUEUED):
            self.resources.start_active(run_id)
        if current is target:
            return
        if target not in ALLOWED[current] and current is not RunStatus.RUNNING:
            self.planning.move(run_id, RunStatus.RUNNING, SUPERVISOR)
        self.planning.move(run_id, target, SUPERVISOR)

    def _recover_step(self, run_id: str, step: StepView) -> None:
        if step.status in (RUNNING, RETRYING) and self._repeatable(step):
            self._set_step(run_id, step.key, PENDING, summary="Restarted after AgentOS was closed.")
        elif step.status in IN_PROGRESS:
            self._finish_step(run_id, step, FAILED, error=("interrupted", INTERRUPTED_ACTION))
        elif step.status == APPROVED:  # approved but not started: ask again rather than act on an old approval
            self._set_step(run_id, step.key, PENDING, summary="Needs approval again after AgentOS was closed.")

    def _repeatable(self, step: StepView) -> bool:
        if step.tool is None:
            return True
        spec = self.catalog.get(step.tool)
        return (spec is not None and not step.requires_approval
                and self.policy.effective_tier(spec.name, spec.risk) is RiskTier.READ)

    # ---- steps ------------------------------------------------------------------------------------------------

    def _run_step(self, run_id: str, key: str) -> None:
        try:
            ctx = self._context(run_id, key)
            try:
                worker = self.worker_registry.select(ctx.step.agent)
            except WorkerSelectionError as exc:
                raise StepFailure("validation", str(exc)) from exc
            self.audit.append("step.dispatched", actor=ctx.actor, run_id=run_id,
                              payload={"step": key, "agent": ctx.step.agent, "tool": ctx.step.tool})
            if ctx.step.tool is None:
                self._reason(ctx, worker)
                return
            spec = self.catalog.get(ctx.step.tool)
            if spec is None:
                raise StepFailure("validation", f"Unknown tool {ctx.step.tool}.")
            try:
                worker.ensure_tool_allowed(spec.name)
            except WorkerToolError as exc:
                raise StepFailure("forbidden", str(exc)) from exc
            args, decision = self._prepare(ctx, spec)
            if not permits(allowed_tools(self.db, run_id), spec.name, decision.tier is RiskTier.READ,
                           decision.requires_approval or ctx.step.requires_approval):
                raise StepFailure("forbidden", REFUSED_UNATTENDED)
            if decision.requires_approval or ctx.step.requires_approval:
                self._request_approval(ctx, spec, args, decision)
                return
            self._call(ctx, spec, args, retry=decision.tier is RiskTier.READ)
        except StepFailure as failure:
            self._fail(run_id, key, failure)
        except ResourceLimit as exc:
            self._limit_failure(run_id, key, exc)
        except Exception:
            log.exception("Step %s of run %s failed unexpectedly", key, run_id)
            self._fail(run_id, key, StepFailure("internal", INTERNAL_STEP))

    def _execute_approved(self, run_id: str, key: str) -> None:
        try:
            ctx = self._context(run_id, key)
            approval = self.approvals.approved_for_step(run_id, key)
            if approval is None:
                raise StepFailure("forbidden", "No approval was found for this action, so it was not run.")
            spec = self.catalog.get(approval.tool)
            if not approval.intact or spec is None or spec.name != ctx.step.tool:
                raise StepFailure("integrity", "The approved action was changed after approval, so it was blocked.")
            try:
                args = spec.args_model.model_validate(approval.payload.get("args"))
            except ValidationError as exc:
                raise StepFailure("validation", _validation_text(exc)) from exc
            decision = self.policy.decide(ctx.owner.role, spec.name, spec.risk)
            if not decision.allowed:
                raise StepFailure("forbidden", decision.reason)
            self.audit.append("action.executing", actor=ctx.actor, run_id=run_id, payload={
                "step": key, "approval_id": approval.approval_id, "tool": spec.name,
                "payload_hash": approval.payload_hash})
            self._call(ctx, spec, args, retry=False, approval=approval)
        except StepFailure as failure:
            self._fail(run_id, key, failure)
        except ResourceLimit as exc:
            self._limit_failure(run_id, key, exc)
        except Exception:
            log.exception("Approved step %s of run %s failed unexpectedly", key, run_id)
            self._fail(run_id, key, StepFailure("internal", INTERNAL_STEP))

    def _prepare(self, ctx: StepContext, spec: ToolSpec) -> tuple[BaseModel, Decision]:
        decision = self.policy.decide(ctx.owner.role, spec.name, spec.risk)
        if not decision.allowed:
            raise StepFailure("forbidden", decision.reason)
        # Only a read may take "the first result" implicitly; a write or an action must name the item it uses.
        lenient = decision.tier is RiskTier.READ and not (decision.requires_approval or ctx.step.requires_approval)
        outputs = {s.key: s.output for s in ctx.run.steps if s.key in ctx.step.depends_on and s.status == SUCCEEDED}
        try:
            filled = resolve(ctx.step.args, outputs, lenient=lenient)
        except TemplateError as exc:
            raise StepFailure("validation", str(exc)) from exc
        try:
            args = spec.args_model.model_validate(filled)
        except ValidationError as exc:
            raise StepFailure("validation", _validation_text(exc)) from exc
        return args, decision

    def _request_approval(self, ctx: StepContext, spec: ToolSpec, args: BaseModel, decision: Decision) -> None:
        tier = RiskTier.HIGH_IMPACT if ctx.step.requires_approval else decision.tier
        payload = {"tool": spec.name, "args": args.model_dump(mode="json"), "step": ctx.step.key,
                   "title": ctx.step.title, "agent": ctx.step.agent, "app": spec.connector, "risk_tier": tier.value}
        with self._lock:
            if self._require_run(ctx.run.run_id).status in TERMINAL:
                raise StepFailure("cancelled", "The run was cancelled.", CANCELLED)
            with self.db.transaction():  # the request and the waiting step exist together or not at all
                self.approvals.request(ctx.run.run_id, ctx.step.key, payload, actor=ctx.actor)
                self._set_step(ctx.run.run_id, ctx.step.key, AWAITING, summary="Waiting for your approval.")

    def _run_with_deadline(self, run_id: str, operation, *, uncertain: bool = False) -> Any:
        """Cooperative per-step deadline. A daemon thread is abandoned, never falsely reported as killed."""
        remaining = self.resources.remaining_seconds(run_id)
        if remaining <= 0:
            raise ResourceLimit("limit_exceeded:active_time", "The step deadline expired before work could start.",
                                uncertain=uncertain)
        outcome: queue.Queue[tuple[bool, Any]] = queue.Queue(maxsize=1)

        def invoke() -> None:
            try:
                outcome.put((True, operation()))
            except Exception as exc:
                outcome.put((False, exc))

        worker = threading.Thread(target=invoke, name=f"agentos-deadline-{run_id[:8]}", daemon=True)
        worker.start()
        worker.join(timeout=remaining)
        if worker.is_alive():
            raise ResourceLimit(
                "limit_exceeded:active_time",
                "The active execution deadline expired. The worker may still be running; its late result will be ignored.",
                uncertain=uncertain)
        succeeded, value = outcome.get_nowait()
        if not succeeded:
            raise value
        return value

    def _limit_failure(self, run_id: str, key: str, exc: ResourceLimit) -> None:
        with self._lock:
            step = self._step(run_id, key)
            if step is not None and step.status in IN_PROGRESS:
                error_class = "verification_failed" if exc.uncertain else exc.reason
                metadata = {"limit_reason": exc.reason, "uncertain": exc.uncertain}
                self._finish_step(run_id, step, FAILED, error=(error_class, exc.message), error_metadata=metadata)
            self.db.execute("UPDATE tool_calls SET status = 'limit_exceeded', finished_at = ?, error_json = ? "
                            "WHERE run_id = ? AND step_key = ? AND status = 'running'",
                            (utc_now(), json.dumps({"class": exc.reason, "message": exc.message,
                                                    "uncertain": exc.uncertain}), run_id, key))
            self._limit_run(run_id, exc)

    def _limit_run(self, run_id: str, exc: ResourceLimit) -> None:
        run = self._require_run(run_id)
        if run.resources and run.resources.limit_reason:
            return
        self.resources.pause_active(run_id)
        now = utc_now()
        self.db.execute("UPDATE runs SET limit_reason = ?, error_class = ?, errors_json = ?, updated_at = ? WHERE run_id = ?",
                        (exc.reason, exc.reason, json.dumps([exc.message]), now, run_id))
        self.approvals.invalidate_run(run_id, "The run reached an execution limit; no further action was started.")
        for step in run.steps:
            if step.status == PENDING:
                self._finish_step(run_id, step, SKIPPED, error=(exc.reason, exc.message),
                                  error_metadata={"limit_reason": exc.reason})
            elif step.status in (AWAITING, APPROVED):
                self._finish_step(run_id, step, CANCELLED, error=(exc.reason, exc.message),
                                  error_metadata={"limit_reason": exc.reason})
        current = self._require_run(run_id)
        self.audit.append("resource.limit_exceeded", actor=SUPERVISOR, run_id=run_id, payload={
            "reason": exc.reason, "uncertain": exc.uncertain,
            "resources": current.resources.to_dict() if current.resources else None})

    def _call(self, ctx: StepContext, spec: ToolSpec, args: BaseModel, *, retry: bool,
              approval: ApprovalView | None = None) -> None:
        run_id, key = ctx.run.run_id, ctx.step.key
        ledger_key = action_key(run_id, key, approval.payload_hash) if approval is not None else None
        if ledger_key is not None and self._settle_earlier_attempt(ctx, spec, args, ledger_key):
            return  # the effect already exists: it was recovered or reused, never performed again
        attempt = 0
        while True:
            attempt += 1
            self.db.execute("UPDATE plan_steps SET attempts = attempts + 1 WHERE run_id = ? AND step_key = ?",
                            (run_id, key))
            self._ensure_still_wanted(run_id, key)
            self.resources.check(run_id)
            self.resources.record_tool_reservation(run_id)  # immediately before a real invocation, never at approval
            call_id = self._record_call(run_id, key, spec.name, args)
            attempt_id = (self.ledger.begin(ledger_key, run_id, key, spec.name, approval.payload_hash,
                                            approval.approval_id) if ledger_key and approval else None)
            tool_context = ToolContext(run_id, key, ctx.owner.profile_id, idempotency_key=ledger_key,
                                       attempt_started_at=utc_now() if ledger_key else None)
            try:
                result = self._run_with_deadline(
                    run_id, lambda: self.registry.run(spec.name, args, tool_context), uncertain=not retry)
                try:
                    self.resources.check(run_id)
                except ResourceLimit as exc:
                    exc.uncertain = not retry
                    raise
            except ResourceLimit:
                self._end_attempt(attempt_id, ATTEMPT_UNCERTAIN, "The deadline passed while the action was running.")
                raise
            except ToolError as err:
                self._end_call(call_id, "failed", error={"class": err.error_class, "message": err.message})
                if retry and err.transient and attempt <= len(self.retry_delays):
                    self._wait_to_retry(ctx, err, self.retry_delays[attempt - 1])
                    continue
                if not retry and err.transient and err.maybe_sent is not False:
                    # an action whose answer was lost may still have happened: say so, so nobody runs it twice
                    self._end_attempt(attempt_id, ATTEMPT_UNCERTAIN, err.message)
                    app = CONNECTOR_LABELS.get(spec.connector, spec.connector)
                    raise StepFailure("verification_failed", f"{err.message} The action may have taken effect anyway; "
                                                             f"check {app} before running it again.",
                                      metadata={"uncertain": True}) from err
                self._end_attempt(attempt_id, ATTEMPT_FAILED, err.message)
                raise StepFailure(err.error_class, err.message) from err
            try:
                output = validate_tool_result(spec.name, spec.result_model, result)
            except ToolResultInvalid as err:
                metadata = err.metadata()
                self._end_call(call_id, "malformed",
                               error={"class": "validation", "message": err.message, **metadata})
                # The connector answered, so an action may have happened: uncertain, never failed or succeeded.
                self._end_attempt(attempt_id, ATTEMPT_UNCERTAIN, "The app's answer could not be validated.")
                # Malformed provider output is permanent and is never retried or propagated downstream.
                raise StepFailure("validation", err.message, metadata=metadata) from err
            self._end_call(call_id, "succeeded" if result.verified else "unverified", summary=result.summary)
            if not result.verified:
                detail = result.verification or "The result could not be checked."
                if not retry:  # an action: it may have happened even though it could not be confirmed
                    detail = f"The action may have taken effect, but AgentOS could not confirm it: {detail}"
                self._end_attempt(attempt_id, ATTEMPT_UNCERTAIN, detail)
                raise StepFailure("verification_failed", detail, metadata={"uncertain": True} if not retry else None)
            self._end_attempt(attempt_id, ATTEMPT_SUCCEEDED, result.verification or "", output=output)
            self._finish_step(run_id, ctx.step, SUCCEEDED, output=output, summary=result.summary,
                              verification=result.verification or None)
            return

    def _end_attempt(self, attempt_id: str | None, status: str, note: str, *, output: Any = None) -> None:
        if attempt_id is None:
            return
        detail: dict[str, Any] = {"note": note[:300]}
        if output is not None:
            detail["output"] = output
        self.ledger.finish(attempt_id, status, external_ref=_external_ref(output), detail=detail)

    def _settle_earlier_attempt(self, ctx: StepContext, spec: ToolSpec, args: BaseModel, ledger_key: str) -> bool:
        """Before acting, look at earlier attempts of this exact approved action. Returns True when the step was
        completed from an effect that already exists; raises when it may exist but cannot be confirmed."""
        prior = self.ledger.latest(ledger_key)
        if prior is None or prior.status == ATTEMPT_FAILED:
            return False  # nothing happened before (or it definitely failed): acting now is safe
        run_id, key = ctx.run.run_id, ctx.step.key
        app = CONNECTOR_LABELS.get(spec.connector, spec.connector)
        if prior.status in ATTEMPT_DONE:
            output = prior.detail.get("output")
            self.audit.append("action.deduplicated", actor=ctx.actor, run_id=run_id,
                              payload={"step": key, "tool": spec.name, "attempt_id": prior.attempt_id})
            self._finish_step(run_id, ctx.step, SUCCEEDED, output=output,
                              summary="Already done in an earlier attempt, so it was not repeated.",
                              verification=f"Recorded as done on {prior.finished_at or prior.started_at}; not sent again.")
            return True
        context = ToolContext(run_id, key, ctx.owner.profile_id, idempotency_key=ledger_key,
                              attempt_started_at=prior.started_at)
        reason = "no check is available for this app"
        found = None
        if self.registry.can_recover(spec.name):
            try:
                found = self.registry.recover(spec.name, args, context)
                reason = "the earlier result was not found"
            except ToolError as err:
                reason = err.message
        if found is not None and found.verified:
            try:
                output = validate_tool_result(spec.name, spec.result_model, found)
            except ToolResultInvalid:
                output, found = None, None
            if found is not None:
                self.ledger.finish(prior.attempt_id, ATTEMPT_RECOVERED, external_ref=_external_ref(output),
                                   detail={"output": output, "note": "Found in the app after a lost response."})
                self.audit.append("action.recovered", actor=ctx.actor, run_id=run_id,
                                  payload={"step": key, "tool": spec.name, "attempt_id": prior.attempt_id})
                self._finish_step(run_id, ctx.step, SUCCEEDED, output=output,
                                  summary=f"Found the earlier attempt's result in {app}; it was not sent again.",
                                  verification=found.verification or f"Found in {app}.")
                return True
        self.ledger.finish(prior.attempt_id, ATTEMPT_UNCERTAIN, external_ref=prior.external_ref,
                           detail={**prior.detail, "note": f"Still unconfirmed: {reason[:200]}"})
        self.audit.append("action.uncertain", actor=ctx.actor, run_id=run_id,
                          payload={"step": key, "tool": spec.name, "attempt_id": prior.attempt_id})
        raise StepFailure("verification_failed",
                          f"An earlier attempt at this exact action may have taken effect in {app}, and AgentOS could "
                          f"not confirm it either way ({reason}), so it was not repeated. Check {app}; to send "
                          "something anyway, edit the action so it is a new one.", metadata={"uncertain": True})

    def _ensure_still_wanted(self, run_id: str, key: str) -> None:
        """Last check before a tool runs: a step queued behind other work must not run after its run was cancelled."""
        with self._lock:
            run = self._require_run(run_id)
            step = next((s for s in run.steps if s.key == key), None)
            if run.status in TERMINAL or step is None or step.status not in (RUNNING, EXECUTING):
                raise StepFailure("cancelled", "The run was cancelled before this step started, so it did not run.",
                                  CANCELLED)

    def _wait_to_retry(self, ctx: StepContext, err: ToolError, delay: float) -> None:
        run_id, key = ctx.run.run_id, ctx.step.key
        self._set_step(run_id, key, RETRYING, summary=f"Retrying: {err.message}")
        self.audit.append("step.retrying", actor=ctx.actor, run_id=run_id,
                          payload={"step": key, "error": excerpt(err.message, SUMMARY_CHARS), "delay_s": delay})
        time.sleep(delay)
        if self._require_run(run_id).status is RunStatus.CANCELLED:
            raise StepFailure("cancelled", "The run was cancelled before the retry.", CANCELLED)
        self._set_step(run_id, key, RUNNING)

    def _reason(self, ctx: StepContext, worker: SpecializedWorker) -> None:
        inputs = tuple(ReasoningInput(s.key, s.title, s.output) for s in ctx.run.steps
                       if s.key in ctx.step.depends_on and s.status == SUCCEEDED)
        fields = required_fields(ctx.run.steps, ctx.step.key)  # what later steps take from this one
        request = ReasoningRequest(ctx.run.goal_text, ctx.step.agent, ctx.step.title, ctx.step.expected_outcome,
                                   inputs, _local_time(), fields, interpretation=ctx.run.interpretation,
                                   run_id=ctx.run.run_id)
        try:
            execution = self._run_with_deadline(ctx.run.run_id, lambda: worker.run(request))
            self.resources.check(ctx.run.run_id)
        except LlmUnavailable as exc:
            raise StepFailure("llm_unavailable", str(exc)) from exc
        except WorkerOutputError as exc:
            raise StepFailure("validation", str(exc)) from exc
        self._finish_step(ctx.run.run_id, ctx.step, SUCCEEDED, output=execution.output, summary=execution.summary)

    # ---- storage helpers --------------------------------------------------------------------------------------

    def _require_run(self, run_id: str) -> RunView:
        run = self.planning.get_run(run_id)
        if run is None:
            raise PlanningError("not_found", "No run with that ID.")
        return run

    def _step(self, run_id: str, key: str) -> StepView | None:
        return next((s for s in self._require_run(run_id).steps if s.key == key), None)

    def _context(self, run_id: str, key: str) -> StepContext:
        run = self._require_run(run_id)
        step = next((s for s in run.steps if s.key == key), None)
        owner = self.profiles.get(run.profile_id)
        if step is None or owner is None:
            raise StepFailure("internal", "The step or the run's owner no longer exists.")
        return StepContext(run, step, owner)

    def _claim(self, run_id: str, step: StepView, status: str) -> str:
        self.db.execute("UPDATE plan_steps SET status = ?, started_at = COALESCE(started_at, ?) "
                        "WHERE run_id = ? AND step_key = ?", (status, utc_now(), run_id, step.key))
        self.audit.append("step.started", actor=f"agent:{step.agent}", run_id=run_id,
                          payload={"step": step.key, "tool": step.tool, "status": status})
        return status

    def _set_step(self, run_id: str, key: str, status: str, *, only_from: tuple[str, ...] | None = None,
                  summary: str | None = None) -> bool:
        sql = "UPDATE plan_steps SET status = ?, summary = ? WHERE run_id = ? AND step_key = ?"
        params: tuple[Any, ...] = (status, summary, run_id, key)
        if only_from:
            sql += f" AND status IN ({','.join('?' * len(only_from))})"
            params += only_from
        return self.db.execute(sql, params).rowcount > 0

    def _finish_step(self, run_id: str, step: StepView, status: str, *, output: Any = None,
                     summary: str | None = None, verification: str | None = None,
                     error: tuple[str, str] | None = None, error_metadata: dict[str, Any] | None = None) -> None:
        error_dict = {"class": error[0], "message": error[1]} if error else None
        if error_dict is not None:
            error_dict.update(error_metadata or {})
        result_json = json.dumps(output, ensure_ascii=False, default=str) if output is not None else None
        shown = summary if summary is not None else (error[1] if error else None)
        self.db.execute(
            "UPDATE plan_steps SET status = ?, result_json = ?, summary = ?, verification = ?, error_json = ?,"
            " finished_at = ? WHERE run_id = ? AND step_key = ?",
            (status, result_json, shown, verification, json.dumps(error_dict) if error_dict else None, utc_now(),
             run_id, step.key))
        audit_error = {**error_dict, "message": excerpt(error_dict["message"], SUMMARY_CHARS)} if error_dict else None
        self.audit.append("step.finished", actor=f"agent:{step.agent}", run_id=run_id, payload={
            "step": step.key, "tool": step.tool, "status": status, "summary": excerpt(shown, SUMMARY_CHARS),
            "verification": excerpt(verification, SUMMARY_CHARS), "error": audit_error})

    def _fail(self, run_id: str, key: str, failure: StepFailure) -> None:
        step = self._step(run_id, key)
        if step is not None:
            self._finish_step(run_id, step, failure.status, error=(failure.error_class, failure.message),
                              error_metadata=failure.metadata)

    def _record_call(self, run_id: str, key: str, tool: str, args: BaseModel) -> str:
        call_id = uuid.uuid4().hex
        self.db.execute("INSERT INTO tool_calls (call_id, run_id, step_key, tool, args_hash, status, started_at)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (call_id, run_id, key, tool, payload_hash({"tool": tool, "args": args.model_dump(mode="json")}),
                         "running", utc_now()))
        return call_id

    def _end_call(self, call_id: str, status: str, *, summary: str | None = None,
                  error: dict[str, Any] | None = None) -> None:
        self.db.execute("UPDATE tool_calls SET status = ?, finished_at = ?, result_json = ?, error_json = ?"
                        " WHERE call_id = ?",
                        (status, utc_now(), json.dumps({"summary": summary}) if summary else None,
                         json.dumps(error) if error else None, call_id))
