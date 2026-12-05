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
import threading
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ValidationError

from agentos.audit import AuditLog
from agentos.catalog import Catalog, ToolSpec
from agentos.db import Database, utc_now
from agentos.governance import Decision, Policy, RiskTier
from agentos.orchestration import approvals as ap
from agentos.orchestration.approvals import ApprovalError, ApprovalService, ApprovalView, payload_hash
from agentos.orchestration.planner import LlmUnavailable, PlanningError, PlanningService, RunView, StepView
from agentos.orchestration.reasoning import (MAX_REASONING_CHARS, ReasonerFactory, ReasoningInput, ReasoningRequest,
                                             structured_or_text)
from agentos.orchestration.report import build_report, final_status
from agentos.orchestration.states import ALLOWED, TERMINAL, RunStatus
from agentos.orchestration.templates import TemplateError, required_fields, resolve
from agentos.profiles import Profile, ProfileStore
from agentos.tools.base import CONNECTOR_LABELS, ToolContext, ToolError, ToolRegistry

MAX_PARALLEL_STEPS = 4
RETRY_DELAYS_S = (1.0, 3.0)
POLL_S = 0.2
SWEEP_INTERVAL_S = 30
SUMMARY_CHARS = 160
SUPERVISOR = "supervisor"

PENDING, RUNNING, RETRYING, AWAITING = "pending", "running", "retrying", "awaiting_approval"
APPROVED, EXECUTING, SUCCEEDED, FAILED = "approved", "executing", "succeeded", "failed"
SKIPPED, REJECTED, EXPIRED, CANCELLED = "skipped", "rejected", "expired", "cancelled"
ENDED_BADLY = frozenset({FAILED, SKIPPED, REJECTED, EXPIRED, CANCELLED})
IN_PROGRESS = frozenset({RUNNING, RETRYING, EXECUTING})
CANCELLABLE = frozenset({RunStatus.CLARIFYING, RunStatus.PLAN_READY, RunStatus.RUNNING,
                         RunStatus.WAITING_FOR_APPROVAL, RunStatus.RETRYING})
UNFINISHED = (RunStatus.RUNNING.value, RunStatus.RETRYING.value, RunStatus.WAITING_FOR_APPROVAL.value)
DECISIONS = frozenset({"approve", "reject", "edit"})

INTERRUPTED_ACTION = ("AgentOS closed while this action was running. It was not repeated, because it may already "
                      "have taken effect; check the app before trying again.")
INTERNAL_STEP = "This step stopped because of an unexpected error. Details are in the backend log."

log = logging.getLogger("agentos.executor")


class StepFailure(Exception):
    def __init__(self, error_class: str, message: str, status: str = FAILED) -> None:
        super().__init__(message)
        self.error_class = error_class
        self.message = message
        self.status = status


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


def _actor(profile: Profile) -> str:
    return f"profile:{profile.profile_id}"


def _validation_text(exc: ValidationError) -> str:
    parts = [f"{'.'.join(str(p) for p in e['loc']) or 'arguments'}: {e['msg']}" for e in exc.errors()[:3]]
    return "Invalid arguments: " + "; ".join(parts) + "."


def _first_line(text: str) -> str:
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    return line if len(line) <= SUMMARY_CHARS else line[:SUMMARY_CHARS - 1] + "…"


def _may_act(profile: Profile, run: RunView) -> bool:
    return profile.role.can_run_tools and (run.profile_id == profile.profile_id or profile.role.can_manage)


class ExecutionEngine:
    def __init__(self, db: Database, audit: AuditLog, catalog: Catalog, policy: Policy, registry: ToolRegistry,
                 approvals: ApprovalService, profiles: ProfileStore, planning: PlanningService,
                 reasoner_factory: ReasonerFactory, *, synchronous: bool = False,
                 retry_delays: tuple[float, ...] = RETRY_DELAYS_S, max_parallel: int = MAX_PARALLEL_STEPS) -> None:
        self.db = db
        self.audit = audit
        self.catalog = catalog
        self.policy = policy
        self.registry = registry
        self.approvals = approvals
        self.profiles = profiles
        self.planning = planning
        self.reasoner_factory = reasoner_factory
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
            self.db.execute("UPDATE runs SET started_at = ? WHERE run_id = ?", (utc_now(), run_id))
            self.audit.append("run.started", actor=_actor(profile), run_id=run_id, profile_id=profile.profile_id,
                              payload={"steps": len(run.steps)})
            self.planning.move(run_id, RunStatus.RUNNING, _actor(profile))
        self._launch(run_id)
        return self._require_run(run_id)

    def cancel(self, profile: Profile, run_id: str) -> RunView:
        with self._lock:
            run = self._require_run(run_id)
            if not _may_act(profile, run):
                raise PlanningError("forbidden", "Only the person who started this run, or an Admin, can cancel it.")
            if run.status not in CANCELLABLE:
                raise PlanningError("conflict", f"This run is {run.status} and can no longer be cancelled.")
            with self.db.transaction():
                self.approvals.invalidate_run(run_id, "The run was cancelled.")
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
        rows = self.db.query(f"SELECT run_id FROM runs WHERE status IN ({','.join('?' * len(UNFINISHED))})",
                             UNFINISHED)
        for row in rows:
            run_id = row["run_id"]
            with self._lock:
                run = self._require_run(run_id)
                for step in run.steps:
                    self._recover_step(run_id, step)
                if run.status is RunStatus.RETRYING:
                    self.planning.move(run_id, RunStatus.RUNNING, SUPERVISOR)
            self.audit.append("run.resumed", actor=SUPERVISOR, run_id=run_id)
            self._launch(run_id)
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
                    if self._stop.is_set() or self._advance(run_id, in_flight):
                        self._active.discard(run_id)  # on shutdown the run stays resumable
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
        status_of = {s.key: s.status for s in run.steps}
        for step in run.steps:  # a wait with no open request could never end: ask again
            if step.status == AWAITING and self.approvals.pending_for_step(run_id, step.key) is None:
                self._set_step(run_id, step.key, PENDING, summary="Approval will be requested again.")
                status_of[step.key] = PENDING
        self._skip_blocked(run, status_of)
        for step in run.steps:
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
        for step in run.steps:  # nothing in flight: anything still open can never finish
            state = status_of[step.key]
            if state in IN_PROGRESS or state == PENDING:
                self._finish_step(run_id, step, FAILED if state in IN_PROGRESS else SKIPPED,
                                  error=("interrupted", "This step could not finish."))
        self._finalize(run_id, final_status(self._require_run(run_id).steps))
        return True

    def _skip_blocked(self, run: RunView, status_of: dict[str, str]) -> None:
        changed = True
        while changed:
            changed = False
            for step in run.steps:
                if status_of[step.key] != PENDING:
                    continue
                blocker = next((d for d in step.depends_on if status_of.get(d) in ENDED_BADLY), None)
                if blocker is not None:
                    self._finish_step(run.run_id, step, SKIPPED, error=(
                        "skipped", f"Skipped because {blocker} {status_of[blocker]}."))
                    status_of[step.key] = SKIPPED
                    changed = True

    def _finalize(self, run_id: str, status: RunStatus) -> None:
        if status is not RunStatus.CANCELLED:
            self._goto(run_id, status)
        run = self._require_run(run_id)
        report = build_report(run, status, self.catalog)
        now = utc_now()
        self.db.execute("UPDATE runs SET final_report_json = ?, finished_at = ?, updated_at = ? WHERE run_id = ?",
                        (json.dumps(report, default=str), now, now, run_id))
        self.audit.append("run.finished", actor=SUPERVISOR, run_id=run_id,
                          payload={"status": status.value, "headline": report["headline"], "counts": report["counts"]})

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
            self.db.execute("UPDATE runs SET error_class = 'internal', errors_json = ? WHERE run_id = ?",
                            (json.dumps([INTERNAL_STEP]), run_id))
            self._finalize(run_id, final_status(self._require_run(run_id).steps))
        except Exception:
            log.exception("Could not close run %s after an unexpected error", run_id)

    def _goto(self, run_id: str, target: RunStatus) -> None:
        current = self._require_run(run_id).status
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
            if ctx.step.tool is None:
                self._reason(ctx)
                return
            spec = self.catalog.get(ctx.step.tool)
            if spec is None:
                raise StepFailure("validation", f"Unknown tool {ctx.step.tool}.")
            args, decision = self._prepare(ctx, spec)
            if decision.requires_approval or ctx.step.requires_approval:
                self._request_approval(ctx, spec, args, decision)
                return
            self._call(ctx, spec, args, retry=decision.tier is RiskTier.READ)
        except StepFailure as failure:
            self._fail(run_id, key, failure)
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
            self._call(ctx, spec, args, retry=False)
        except StepFailure as failure:
            self._fail(run_id, key, failure)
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

    def _call(self, ctx: StepContext, spec: ToolSpec, args: BaseModel, *, retry: bool) -> None:
        run_id, key = ctx.run.run_id, ctx.step.key
        tool_context = ToolContext(run_id, key, ctx.owner.profile_id)
        attempt = 0
        while True:
            attempt += 1
            self.db.execute("UPDATE plan_steps SET attempts = ? WHERE run_id = ? AND step_key = ?",
                            (attempt, run_id, key))
            self._ensure_still_wanted(run_id, key)
            call_id = self._record_call(run_id, key, spec.name, args)
            try:
                result = self.registry.run(spec.name, args, tool_context)
            except ToolError as err:
                self._end_call(call_id, "failed", error={"class": err.error_class, "message": err.message})
                if retry and err.transient and attempt <= len(self.retry_delays):
                    self._wait_to_retry(ctx, err, self.retry_delays[attempt - 1])
                    continue
                if not retry and err.transient and err.maybe_sent is not False:
                    # an action whose answer was lost may still have happened: say so, so nobody runs it twice
                    app = CONNECTOR_LABELS.get(spec.connector, spec.connector)
                    raise StepFailure("verification_failed", f"{err.message} The action may have taken effect anyway; "
                                                             f"check {app} before running it again.") from err
                raise StepFailure(err.error_class, err.message) from err
            self._end_call(call_id, "succeeded" if result.verified else "unverified", summary=result.summary)
            if not result.verified:
                detail = result.verification or "The result could not be checked."
                if not retry:  # an action: it may have happened even though it could not be confirmed
                    detail = f"The action may have taken effect, but AgentOS could not confirm it: {detail}"
                raise StepFailure("verification_failed", detail)
            self._finish_step(run_id, ctx.step, SUCCEEDED, output=result.output, summary=result.summary,
                              verification=result.verification or None)
            return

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
                          payload={"step": key, "error": err.message, "delay_s": delay})
        time.sleep(delay)
        if self._require_run(run_id).status is RunStatus.CANCELLED:
            raise StepFailure("cancelled", "The run was cancelled before the retry.", CANCELLED)
        self._set_step(run_id, key, RUNNING)

    def _reason(self, ctx: StepContext) -> None:
        inputs = tuple(ReasoningInput(s.key, s.title, s.output) for s in ctx.run.steps
                       if s.key in ctx.step.depends_on and s.status == SUCCEEDED)
        fields = required_fields(ctx.run.steps, ctx.step.key)  # what later steps take from this one
        request = ReasoningRequest(ctx.run.goal_text, ctx.step.agent, ctx.step.title, ctx.step.expected_outcome,
                                   inputs, _local_time(), fields)
        try:
            text = (self.reasoner_factory().run(request) or "").strip()
        except LlmUnavailable as exc:
            raise StepFailure("llm_unavailable", str(exc)) from exc
        if not text:
            raise StepFailure("failed", "The AI model returned an empty answer.")
        output = structured_or_text(text[:MAX_REASONING_CHARS])
        missing = [f for f in fields if not isinstance(output, dict) or f not in output]
        if missing:
            raise StepFailure("failed", f"The AI model did not return {', '.join(missing)}, which the next steps "
                                        "need. Nothing was sent; run the goal again.")
        summary = (f"Prepared {', '.join(list(output)[:6])}." if isinstance(output, dict) else _first_line(text))
        self._finish_step(ctx.run.run_id, ctx.step, SUCCEEDED, output=output, summary=summary)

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
                     error: tuple[str, str] | None = None) -> None:
        error_dict = {"class": error[0], "message": error[1]} if error else None
        result_json = json.dumps(output, ensure_ascii=False, default=str) if output is not None else None
        shown = summary if summary is not None else (error[1] if error else None)
        self.db.execute(
            "UPDATE plan_steps SET status = ?, result_json = ?, summary = ?, verification = ?, error_json = ?,"
            " finished_at = ? WHERE run_id = ? AND step_key = ?",
            (status, result_json, shown, verification, json.dumps(error_dict) if error_dict else None, utc_now(),
             run_id, step.key))
        self.audit.append("step.finished", actor=f"agent:{step.agent}", run_id=run_id, payload={
            "step": step.key, "tool": step.tool, "status": status, "summary": shown, "verification": verification,
            "error": error_dict})

    def _fail(self, run_id: str, key: str, failure: StepFailure) -> None:
        step = self._step(run_id, key)
        if step is not None:
            self._finish_step(run_id, step, failure.status, error=(failure.error_class, failure.message))

    def _record_call(self, run_id: str, key: str, tool: str, args: BaseModel) -> str:
        call_id = uuid.uuid4().hex
        self.db.execute("INSERT INTO tool_calls (call_id, run_id, step_key, tool, args_hash, status, started_at)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (call_id, run_id, key, tool, payload_hash({"tool": tool, "args": args.model_dump(mode="json")}),
                         "running", utc_now()))
        return call_id

    def _end_call(self, call_id: str, status: str, *, summary: str | None = None,
                  error: dict[str, str] | None = None) -> None:
        self.db.execute("UPDATE tool_calls SET status = ?, finished_at = ?, result_json = ?, error_json = ?"
                        " WHERE call_id = ?",
                        (status, utc_now(), json.dumps({"summary": summary}) if summary else None,
                         json.dumps(error) if error else None, call_id))
