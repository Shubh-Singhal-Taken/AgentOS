"""Execution engine and approval gate. Fake tool handlers record calls; nothing real is sent or changed."""
import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from agentos.audit import AuditLog
from agentos.catalog import default_catalog
from agentos.db import Database
from agentos.governance import Policy, RiskTier, Role
from agentos.orchestration.approvals import ApprovalError, ApprovalService
from agentos.orchestration.executor import ExecutionEngine
from agentos.orchestration.plan import PlanDraft, PlanStepDraft
from agentos.orchestration.planner import LlmUnavailable, PlanningError, PlanningService
from agentos.orchestration.states import RunStatus
from agentos.profiles import Profile, ProfileStore
from agentos.tools.base import ConnectorState, ToolError, ToolRegistry, ToolResult

AGENDA = "Agenda: pricing, launch date"


def worker_response(content: str = AGENDA, fields: dict | None = None) -> str:
    return json.dumps({"summary": "Prepared the requested result.", "content": content, "fields": fields or {}})


def fake_tool_output(name: str) -> Any:
    """Valid representative payloads for the production schemas used by these fake connectors."""
    return {
        "files.search": [], "web.search": [], "discord.read_channel": [],
        "files.read": {"path": "D:\notes.txt", "name": "notes.txt", "text": "notes",
                        "truncated": False, "characters": 5},
        "files.delete": {"recycled": "D:\notes.txt"},
        "discord.post_message": {"message_id": "m1", "channel": "#atlas-dev"},
        "slack.post_message": {"ts": "1764760000.000300", "channel": "#atlas-dev",
                                "permalink": "https://example.slack.com/archives/C1/p1764760000000300"},
        "gmail.send": {"message_id": "m1", "thread_id": "t1"},
    }[name]


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class ScriptedReasoner:
    def run(self, request: Any) -> str:
        return worker_response()


class ScriptedGenerator:
    def __init__(self, draft: PlanDraft) -> None:
        self.draft = draft

    def generate(self, request: Any) -> PlanDraft:
        return self.draft


class World:
    """Everything an engine test needs, with fake tools that record their calls."""

    def __init__(self, steps: list[PlanStepDraft], *, policy: Policy | None = None,
                 unready: frozenset[str] = frozenset(), handlers: dict[str, Callable] | None = None,
                 replanner: Any | None = None) -> None:
        self.db = Database.in_memory()
        self.audit = AuditLog(self.db)
        self.profiles = ProfileStore(self.db)
        self.clock = Clock()
        self.calls: list[tuple[str, dict]] = []
        self.registry = ToolRegistry()
        for name in ("files.search", "files.read", "web.search", "discord.read_channel", "discord.post_message",
                     "slack.post_message", "gmail.send", "files.delete"):
            self.registry.register(name, (handlers or {}).get(name, self._recorder(name)))
        for connector in ("files", "web", "google", "slack", "discord", "github", "memory"):
            self.registry.register_connector(connector, lambda c=connector: ConnectorState(c, c not in unready, ""))
        generator = ScriptedGenerator(PlanDraft(summary="Test plan", steps=steps))
        planning = PlanningService(self.db, self.audit, default_catalog(), Policy.default(), lambda: generator)
        self.approvals = ApprovalService(self.db, self.audit, clock=self.clock)
        self.engine = ExecutionEngine(self.db, self.audit, default_catalog(), policy or Policy.default(), self.registry,
                                      self.approvals, self.profiles, planning, lambda: ScriptedReasoner(),
                                      synchronous=True, retry_delays=(0.0, 0.0),
                                      replanner_factory=(lambda: replanner) if replanner is not None else None)
        self.owner = self.profiles.create("Maya", Role.MEMBER)
        self.run_id = planning.submit_goal(self.owner, "test goal").run_id

    def _recorder(self, name: str) -> Callable:
        def handler(args: Any, context: Any) -> ToolResult:
            self.calls.append((name, args.model_dump(mode="json")))
            return ToolResult(fake_tool_output(name), f"{name} done")
        return handler

    def start(self, profile: Profile | None = None):
        return self.engine.start(profile or self.owner, self.run_id)

    def run(self):
        run = self.engine.planning.get_run(self.run_id)
        assert run is not None
        return run

    def step(self, key: str):
        return next(s for s in self.run().steps if s.key == key)

    def pending_approval(self):
        pending = self.approvals.list(status="pending", run_id=self.run_id)
        assert len(pending) == 1
        return pending[0]


def s(key: str, agent: str, tool: str | None, args: dict | None = None, deps: list[str] | None = None) -> PlanStepDraft:
    return PlanStepDraft(key=key, title=f"Step {key}", agent=agent, tool=tool, args=args or {},
                         depends_on=deps or [], expected_outcome="done")


POST_PLAN = [s("S1", "communication", None),
             s("S2", "communication", "discord.post_message", {"channel": "atlas-dev", "content": "{{S1.output}}"}, ["S1"])]


def test_independent_steps_run_at_the_same_time() -> None:
    barrier = threading.Barrier(2, timeout=3)

    def meet(name: str) -> Callable:
        def handler(args: Any, context: Any) -> ToolResult:
            barrier.wait()  # raises BrokenBarrierError (the step fails) unless both steps run in parallel
            return ToolResult([], f"{name} done")
        return handler

    world = World([s("S1", "file_data", "files.search", {"query": "notes"}),
                   s("S2", "research", "web.search", {"query": "atlas"}),
                   s("S3", "communication", None, deps=["S1", "S2"])],
                  handlers={"files.search": meet("files"), "web.search": meet("web")})

    world.start()

    assert world.run().status is RunStatus.SUCCEEDED
    assert world.step("S3").status == "succeeded"
    assert world.step("S3").output == AGENDA


def test_high_impact_step_waits_and_nothing_is_sent() -> None:
    world = World(POST_PLAN)

    world.start()

    assert world.run().status is RunStatus.WAITING_FOR_APPROVAL
    assert world.step("S2").status == "awaiting_approval"
    assert world.calls == []
    assert world.pending_approval().payload["args"] == {"channel": "atlas-dev", "content": AGENDA}


def test_a_slack_post_waits_for_approval_and_nothing_is_sent() -> None:
    world = World([s("S1", "communication", None),
                   s("S2", "communication", "slack.post_message", {"channel": "atlas-dev", "text": "{{S1.output}}"},
                     ["S1"])])

    world.start()

    assert world.step("S2").status == "awaiting_approval"
    assert world.calls == []
    assert world.pending_approval().payload["args"] == {"channel": "atlas-dev", "text": AGENDA}


def test_approval_executes_exactly_the_approved_payload() -> None:
    world = World(POST_PLAN)
    world.start()
    approval = world.pending_approval()

    world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)

    assert world.calls == [("discord.post_message", {"channel": "atlas-dev", "content": AGENDA})]
    run = world.run()
    assert run.status is RunStatus.SUCCEEDED
    assert run.final_report is not None and run.final_report["status"] == "SUCCEEDED"
    types = [e.event_type for e in world.audit.list(run_id=world.run_id)]
    assert "approval.approved" in types and "run.finished" in types
    assert world.audit.verify().verified


def test_approval_needs_the_native_confirmation() -> None:
    world = World(POST_PLAN)
    world.start()
    approval = world.pending_approval()

    with pytest.raises(ApprovalError) as caught:
        world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=False)

    assert caught.value.error_class == "confirmation_required"
    assert world.calls == []


def test_approval_of_a_payload_you_did_not_see_is_refused() -> None:
    world = World(POST_PLAN)
    world.start()
    approval = world.pending_approval()

    with pytest.raises(ApprovalError) as caught:
        world.engine.decide(world.owner, approval.approval_id, "approve", "0" * 64, confirmed=True)

    assert caught.value.error_class == "conflict"
    assert world.calls == []


def test_tampered_approval_payload_is_never_executed() -> None:
    world = World(POST_PLAN)
    world.start()
    approval = world.pending_approval()
    world.db.execute("UPDATE approvals SET payload_json = replace(payload_json, 'atlas-dev', 'general')"
                     " WHERE approval_id = ?", (approval.approval_id,))

    with pytest.raises(ApprovalError) as caught:
        world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)

    assert caught.value.error_class == "conflict"
    assert world.calls == []


def test_rejected_action_is_not_executed_and_the_run_is_partial() -> None:
    world = World(POST_PLAN)
    world.start()
    approval = world.pending_approval()

    world.engine.decide(world.owner, approval.approval_id, "reject", approval.payload_hash, reason="Not yet")

    assert world.calls == []
    assert world.step("S2").status == "rejected"
    assert world.run().status is RunStatus.PARTIALLY_SUCCEEDED


def test_editing_invalidates_the_old_approval_and_needs_a_new_one() -> None:
    world = World(POST_PLAN)
    world.start()
    old = world.pending_approval()

    new = world.engine.decide(world.owner, old.approval_id, "edit", old.payload_hash,
                              edited_args={"channel": "atlas-dev", "content": "Edited agenda"})

    assert new.approval_id != old.approval_id and new.status == "pending" and new.edited_from == old.approval_id
    with pytest.raises(ApprovalError):
        world.engine.decide(world.owner, old.approval_id, "approve", old.payload_hash, confirmed=True)
    assert world.calls == []
    world.engine.decide(world.owner, new.approval_id, "approve", new.payload_hash, confirmed=True)
    assert world.calls == [("discord.post_message", {"channel": "atlas-dev", "content": "Edited agenda"})]


def test_edited_arguments_are_validated() -> None:
    world = World(POST_PLAN)
    world.start()
    old = world.pending_approval()

    with pytest.raises(ApprovalError) as caught:
        world.engine.decide(world.owner, old.approval_id, "edit", old.payload_hash,
                            edited_args={"channel": "atlas-dev", "content": "x", "everyone": True})

    assert caught.value.error_class == "validation"
    assert world.pending_approval().approval_id == old.approval_id


def test_expired_approval_is_never_executed() -> None:
    world = World(POST_PLAN)
    world.start()
    approval = world.pending_approval()
    world.clock.now += timedelta(minutes=16)

    world.engine.expire_and_resume()

    assert world.step("S2").status == "expired"
    assert world.run().status is RunStatus.PARTIALLY_SUCCEEDED
    with pytest.raises(ApprovalError):
        world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)
    assert world.calls == []


def test_transient_read_failures_are_retried() -> None:
    attempts: list[int] = []

    def flaky(args: Any, context: Any) -> ToolResult:
        attempts.append(1)
        if len(attempts) == 1:
            raise ToolError("transient", "busy", transient=True)
        return ToolResult([], "found")

    world = World([s("S1", "file_data", "files.search", {"query": "notes"})], handlers={"files.search": flaky})
    world.start()

    assert len(attempts) == 2
    assert world.step("S1").status == "succeeded"
    assert world.step("S1").attempts == 2


def test_high_impact_actions_are_never_retried_automatically() -> None:
    attempts: list[int] = []

    def flaky_post(args: Any, context: Any) -> ToolResult:
        attempts.append(1)
        raise ToolError("transient", "timeout", transient=True)

    world = World(POST_PLAN, handlers={"discord.post_message": flaky_post})
    world.start()
    approval = world.pending_approval()
    world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)

    assert len(attempts) == 1
    assert world.step("S2").status == "failed"


def _approve_post_failing_with(error: ToolError) -> World:
    def failing_post(args: Any, context: Any) -> ToolResult:
        raise error

    world = World(POST_PLAN, handlers={"discord.post_message": failing_post})
    world.start()
    approval = world.pending_approval()
    world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)
    return world


def test_an_action_whose_answer_was_lost_is_reported_as_possibly_done() -> None:
    world = _approve_post_failing_with(ToolError("transient", "Discord did not answer in time.", transient=True))

    error = world.step("S2").error
    assert error is not None and error["class"] == "verification_failed"
    assert "may have taken effect" in error["message"] and "Discord" in error["message"]


def test_an_action_that_certainly_did_not_run_is_a_plain_failure() -> None:
    world = _approve_post_failing_with(ToolError("transient", "Discord is busy (HTTP 429).", transient=True,
                                                 maybe_sent=False))

    error = world.step("S2").error
    assert error is not None and error["class"] == "transient" and "may have" not in error["message"]


def test_unverified_result_is_a_failure() -> None:
    def unverified(args: Any, context: Any) -> ToolResult:
        return ToolResult([], "sent?", verified=False, verification="Message not found in the channel.")

    world = World([s("S1", "file_data", "files.search", {"query": "notes"})], handlers={"files.search": unverified})
    world.start()

    step = world.step("S1")
    assert step.status == "failed"
    assert step.error is not None and step.error["class"] == "verification_failed"
    assert world.run().status is RunStatus.FAILED


def test_failed_step_skips_the_steps_that_depend_on_it() -> None:
    def broken(args: Any, context: Any) -> ToolResult:
        raise ToolError("not_found", "no such folder")

    world = World([s("S1", "file_data", "files.search", {"query": "notes"}),
                   s("S2", "communication", None, deps=["S1"])], handlers={"files.search": broken})
    world.start()

    assert world.step("S1").status == "failed"
    assert world.step("S2").status == "skipped"
    assert world.run().status is RunStatus.FAILED


def test_policy_is_checked_again_when_the_step_runs() -> None:
    stricter = Policy.default().with_override("files.search", RiskTier.HIGH_IMPACT)
    world = World([s("S1", "file_data", "files.search", {"query": "notes"})], policy=stricter)

    world.start()

    assert world.step("S1").status == "awaiting_approval"
    assert world.calls == []


def test_a_plan_needing_an_unconnected_app_cannot_start() -> None:
    world = World(POST_PLAN, unready=frozenset({"discord"}))

    with pytest.raises(PlanningError) as caught:
        world.start()

    assert caught.value.error_class == "not_connected"
    assert world.run().status is RunStatus.PLAN_READY


def test_only_a_ready_plan_can_start_and_only_once() -> None:
    world = World([s("S1", "file_data", "files.search", {"query": "notes"})])
    world.start()

    with pytest.raises(PlanningError) as caught:
        world.start()

    assert caught.value.error_class == "conflict"
    assert len(world.calls) == 1


def test_another_member_cannot_start_or_cancel_the_run() -> None:
    world = World(POST_PLAN)
    other = world.profiles.create("Daniel", Role.MEMBER)

    with pytest.raises(PlanningError) as caught:
        world.start(other)
    assert caught.value.error_class == "forbidden"
    with pytest.raises(PlanningError):
        world.engine.cancel(other, world.run_id)


def test_cancelling_invalidates_pending_approvals() -> None:
    world = World(POST_PLAN)
    world.start()
    approval = world.pending_approval()

    world.engine.cancel(world.owner, world.run_id)

    assert world.run().status is RunStatus.CANCELLED
    assert world.step("S2").status == "cancelled"
    with pytest.raises(ApprovalError):
        world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)
    assert world.calls == []


def test_only_the_owner_or_an_admin_can_decide() -> None:
    world = World(POST_PLAN)
    world.start()
    approval = world.pending_approval()
    other = world.profiles.create("Daniel", Role.MEMBER)
    auditor = world.profiles.create("Ines", Role.AUDITOR)

    for profile in (other, auditor):
        with pytest.raises(ApprovalError) as caught:
            world.engine.decide(profile, approval.approval_id, "approve", approval.payload_hash, confirmed=True)
        assert caught.value.error_class == "forbidden"
    assert world.calls == []


def test_admin_can_approve_a_members_action() -> None:
    world = World(POST_PLAN)
    world.start()
    approval = world.pending_approval()
    admin = world.profiles.create("Priya", Role.ADMIN)

    world.engine.decide(admin, approval.approval_id, "approve", approval.payload_hash, confirmed=True)

    assert len(world.calls) == 1


FIELD_PLAN = [s("S1", "communication", None),
              s("S2", "communication", "discord.post_message",
                {"channel": "atlas-dev", "content": "{{S1.output.agenda}}"}, ["S1"])]


def test_a_reasoning_step_must_return_the_fields_later_steps_use() -> None:
    world = World(FIELD_PLAN)  # the scripted reasoner answers in plain text, not JSON

    world.start()

    assert world.step("S1").status == "failed" and "agenda" in world.step("S1").error["message"]
    assert world.step("S2").status == "skipped"
    assert world.calls == [] and world.approvals.list(run_id=world.run_id) == []


def test_reasoning_fields_flow_into_the_action_waiting_for_approval() -> None:
    class JsonReasoner:
        def __init__(self) -> None:
            self.requests: list[Any] = []

        def run(self, request: Any) -> str:
            self.requests.append(request)
            return worker_response("1. Pricing 2. Launch", {"agenda": "1. Pricing 2. Launch"})

    reasoner = JsonReasoner()
    world = World(FIELD_PLAN)
    world.engine.reasoner_factory = lambda: reasoner

    world.start()

    assert reasoner.requests[0].required_fields == ("agenda",)
    assert world.pending_approval().payload["args"]["content"] == "1. Pricing 2. Launch"


def test_worker_selection_adds_the_role_contract_and_audits_dispatch() -> None:
    class RecordingReasoner:
        def __init__(self) -> None:
            self.requests: list[Any] = []

        def run(self, request: Any) -> str:
            self.requests.append(request)
            return worker_response("A source-backed answer")

    reasoner = RecordingReasoner()
    world = World([s("S1", "research", None)])
    world.engine.reasoner_factory = lambda: reasoner

    world.start()

    request = reasoner.requests[0]
    assert "Research responsibilities" in request.worker_instructions
    assert request.output_schema["title"] == "ResearchResult"
    assert world.step("S1").output == "A source-backed answer"
    dispatched = [e for e in world.audit.list(run_id=world.run_id) if e.event_type == "step.dispatched"]
    assert len(dispatched) == 1 and dispatched[0].payload["agent"] == "research"


def test_invalid_worker_output_is_a_validation_failure_and_blocks_the_action() -> None:
    class MalformedReasoner:
        def run(self, request: Any) -> str:
            return "This is not the required JSON envelope."

    world = World(POST_PLAN)
    world.engine.reasoner_factory = lambda: MalformedReasoner()

    world.start()

    step = world.step("S1")
    assert step.status == "failed" and step.error["class"] == "validation"
    assert world.step("S2").status == "skipped"
    assert world.calls == [] and world.approvals.list(run_id=world.run_id) == []
    assert world.run().status is RunStatus.FAILED


def test_worker_provider_failure_is_honest_and_blocks_the_action() -> None:
    class OfflineReasoner:
        def run(self, request: Any) -> str:
            raise LlmUnavailable("The test provider is offline.")

    world = World(POST_PLAN)
    world.engine.reasoner_factory = lambda: OfflineReasoner()

    world.start()

    step = world.step("S1")
    assert step.status == "failed" and step.error["class"] == "llm_unavailable"
    assert "offline" in step.error["message"]
    assert world.step("S2").status == "skipped"
    assert world.calls == [] and world.approvals.list(run_id=world.run_id) == []


def test_worker_tool_allowlist_is_checked_again_at_execution() -> None:
    world = World([s("S1", "communication", "discord.post_message", {"channel": "atlas-dev", "content": "hi"})])
    # Simulate a tampered stored step: plan validation originally approved Communication for this tool.
    world.db.execute("UPDATE plan_steps SET agent = 'research' WHERE run_id = ? AND step_key = 'S1'", (world.run_id,))

    world.start()

    step = world.step("S1")
    assert step.status == "failed" and step.error["class"] == "forbidden"
    assert "not allowed" in step.error["message"]
    assert world.calls == [] and world.approvals.list(run_id=world.run_id) == []


def test_a_step_queued_before_cancel_never_runs() -> None:
    world = World([s("S1", "file_data", "files.search", {"query": "notes"})])
    world.db.execute("UPDATE runs SET status = 'RUNNING' WHERE run_id = ?", (world.run_id,))
    world.db.execute("UPDATE plan_steps SET status = 'running' WHERE run_id = ?", (world.run_id,))
    world.engine.cancel(world.owner, world.run_id)

    world.engine._run_step(world.run_id, "S1")  # the pool thread reaching the step only now

    assert world.calls == []
    assert world.step("S1").status == "cancelled"


def test_an_approved_action_queued_before_cancel_never_runs() -> None:
    world = World(POST_PLAN)
    world.start()
    approval = world.pending_approval()
    world.approvals.close(approval.approval_id, "approved", by=world.owner.profile_id)
    world.db.execute("UPDATE plan_steps SET status = 'executing' WHERE run_id = ? AND step_key = 'S2'", (world.run_id,))
    world.db.execute("UPDATE runs SET status = 'RUNNING' WHERE run_id = ?", (world.run_id,))
    world.engine.cancel(world.owner, world.run_id)

    world.engine._execute_approved(world.run_id, "S2")

    assert world.calls == []
    assert world.step("S2").status == "cancelled"


def test_a_wait_without_an_open_request_asks_again_on_resume() -> None:
    world = World(POST_PLAN)
    world.start()
    lost = world.pending_approval()
    world.db.execute("UPDATE approvals SET status = 'invalidated' WHERE approval_id = ?", (lost.approval_id,))

    world.engine.resume_interrupted()

    fresh = world.pending_approval()
    assert fresh.approval_id != lost.approval_id and fresh.payload_hash == lost.payload_hash
    assert world.step("S2").status == "awaiting_approval"
    assert world.calls == []


def test_approving_after_the_run_ended_is_refused() -> None:
    world = World(POST_PLAN)
    world.start()
    approval = world.pending_approval()
    world.db.execute("UPDATE runs SET status = 'FAILED' WHERE run_id = ?", (world.run_id,))

    with pytest.raises(ApprovalError) as caught:
        world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)

    assert caught.value.error_class == "conflict"
    assert world.approvals.get(approval.approval_id).status == "invalidated"
    assert world.calls == []


def test_interrupted_runs_resume_without_repeating_actions() -> None:
    world = World([s("S1", "file_data", "files.search", {"query": "notes"}),
                   s("S2", "communication", "discord.post_message", {"channel": "atlas-dev", "content": "hi"})])
    world.db.execute("UPDATE runs SET status = 'RUNNING' WHERE run_id = ?", (world.run_id,))
    world.db.execute("UPDATE plan_steps SET status = 'running' WHERE run_id = ? AND step_key = 'S1'", (world.run_id,))
    world.db.execute("UPDATE plan_steps SET status = 'executing' WHERE run_id = ? AND step_key = 'S2'", (world.run_id,))

    resumed = world.engine.resume_interrupted()

    assert resumed == 1
    assert world.step("S1").status == "succeeded"  # a read is safe to repeat
    assert world.step("S2").status == "failed"  # a post may already have gone out: never repeated automatically
    assert ("discord.post_message", {"channel": "atlas-dev", "content": "hi"}) not in world.calls
    assert world.run().status is RunStatus.PARTIALLY_SUCCEEDED
