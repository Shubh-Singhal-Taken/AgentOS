"""W05-A execution budgets, actual usage accounting, admission and migration. No live services are used."""
from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from agentos import db as db_module
from agentos.db import Database
from agentos.governance import Role
from agentos.llm.generator import LangChainPlanGenerator, LlmPlan, LlmPlanStep
from agentos.llm.reasoner import LangChainReasoner
from agentos.llm.replanner import LangChainReplanner
from agentos.migrations import MIGRATIONS
from agentos.orchestration.plan import PlanDraft, PlanStepDraft
from agentos.orchestration.resources import BudgetSettings, TokenUsage, usage_from_response
from agentos.orchestration.states import RunStatus
from agentos.services import AppServices
from agentos.tools.base import ConnectorState, ToolRegistry, ToolResult
from test_api_settings import App
from test_executor import World, s, worker_response
from test_replanning import read_step, replacement, recovered_messages


def test_tool_call_limit_stops_before_excess_invocation() -> None:
    attempts: list[str] = []

    def read(args: Any, context: Any) -> ToolResult:
        attempts.append(args.query)
        return ToolResult([], "No matches")

    world = World([s("S1", "file_data", "files.search", {"query": "first"}),
                   s("S2", "file_data", "files.search", {"query": "second"}, ["S1"]),
                   s("S3", "communication", None, deps=["S2"])], handlers={"files.search": read})
    world.db.execute("UPDATE runs SET tool_call_limit = 1 WHERE run_id = ?", (world.run_id,))

    world.start()

    assert attempts == ["first"]
    assert world.step("S1").status == "succeeded"
    assert world.step("S2").status == "failed" and world.step("S2").error["class"] == "limit_exceeded:tool_calls"
    assert world.step("S3").status == "skipped"
    resources = world.run().resources
    assert resources.tool_call_count == 1 and resources.limit_reason == "limit_exceeded:tool_calls"
    assert len(world.db.query("SELECT * FROM tool_calls WHERE run_id = ?", (world.run_id,))) == 1
    assert world.run().status is not RunStatus.SUCCEEDED
    assert world.run().final_report["limit_reason"] == "limit_exceeded:tool_calls"


def test_active_time_timeout_during_read_prevents_dependents_and_late_output() -> None:
    started, release = threading.Event(), threading.Event()

    def slow(args: Any, context: Any) -> ToolResult:
        started.set()
        release.wait(3)
        return ToolResult([], "Late read")

    world = World([s("S1", "file_data", "files.search", {"query": "notes"}),
                   s("S2", "communication", None, deps=["S1"])], handlers={"files.search": slow})
    world.db.execute("UPDATE runs SET active_time_limit_seconds = 1 WHERE run_id = ?", (world.run_id,))

    world.start()
    release.set()
    time.sleep(0.05)

    assert started.is_set()
    assert world.step("S1").status == "failed" and world.step("S1").output is None
    assert world.step("S1").error["class"] == "limit_exceeded:active_time"
    assert world.step("S2").status == "skipped"
    assert world.run().resources.limit_reason == "limit_exceeded:active_time"
    assert world.run().status is RunStatus.FAILED
    assert world.db.query_one("SELECT status FROM tool_calls WHERE run_id = ?", (world.run_id,))["status"] == "limit_exceeded"


def test_timeout_during_write_is_uncertain_not_cancelled_or_retried() -> None:
    release = threading.Event()
    attempts: list[int] = []

    def slow_post(args: Any, context: Any) -> ToolResult:
        attempts.append(1)
        release.wait(3)
        return ToolResult({"message_id": "late", "channel": "#atlas-dev"}, "Late post")

    world = World([s("S1", "communication", "discord.post_message", {"channel": "atlas-dev", "content": "Once"})],
                  handlers={"discord.post_message": slow_post})
    world.db.execute("UPDATE runs SET active_time_limit_seconds = 1 WHERE run_id = ?", (world.run_id,))
    world.start()
    approval = world.pending_approval()

    world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)
    release.set()
    time.sleep(0.05)

    step = world.step("S1")
    assert step.status == "failed" and step.output is None and step.attempts == 1
    assert step.error["class"] == "verification_failed"
    assert step.error["limit_reason"] == "limit_exceeded:active_time" and step.error["uncertain"] is True
    assert len(attempts) == 1 and world.run().replans == ()
    assert world.run().status is RunStatus.FAILED
    assert world.run().final_report["actions"][0]["status"] == "failed"


class StructuredModel:
    def __init__(self, value: Any, usage: dict[str, int] | None) -> None:
        self.value = value
        self.usage = usage

    def with_structured_output(self, schema: Any, method: str | None = None, include_raw: bool = False):
        return self

    def invoke(self, messages: list[Any]) -> dict[str, Any]:
        metadata = dict(self.usage or {})
        if metadata and "total_tokens" not in metadata:
            metadata["total_tokens"] = metadata.get("input_tokens", 0) + metadata.get("output_tokens", 0)
        raw = (AIMessage(content="", usage_metadata=metadata) if metadata else AIMessage(content=""))
        return {"parsed": self.value, "raw": raw}


def plan_draft() -> LlmPlan:
    return LlmPlan(summary="Read a channel", steps=[LlmPlanStep(
        key="S1", title="Read channel", agent="communication", tool="discord.read_channel",
        args_json='{"channel":"atlas-dev"}', depends_on=[], expected_outcome="Messages")])


def test_planning_usage_is_persisted_and_token_budget_is_enforced() -> None:
    model = StructuredModel(plan_draft(), {"input_tokens": 2, "output_tokens": 3, "total_tokens": 5})
    services = AppServices.create(Database.in_memory(), generator_factory=lambda: None, llm_status=lambda: {})
    generator = LangChainPlanGenerator(model, "Fake", usage=services.planning.resources.record_usage)
    services.planning.generator_factory = lambda: generator
    owner = services.profiles.create("Maya", Role.MEMBER)

    run = services.planning.submit_goal(owner, "Read #atlas-dev")

    assert run.status is RunStatus.PLAN_READY
    assert run.resources.total_tokens == 5 and run.resources.input_tokens == 2 and run.resources.output_tokens == 3
    assert run.resources.llm_call_count == 1 and run.resources.token_usage_available is True


def test_planning_token_budget_failure_prevents_execution() -> None:
    services = AppServices.create(Database.in_memory(), generator_factory=lambda: None, llm_status=lambda: {},
                                  resource_settings=BudgetSettings(token_budget=4))
    generator = LangChainPlanGenerator(StructuredModel(plan_draft(), {"input_tokens": 2, "output_tokens": 3}),
                                       "Fake", usage=services.planning.resources.record_usage)
    services.planning.generator_factory = lambda: generator
    owner = services.profiles.create("Maya", Role.MEMBER)

    run = services.planning.submit_goal(owner, "Read #atlas-dev")

    assert run.status is RunStatus.FAILED and run.error_class == "limit_exceeded:total_tokens"
    assert run.resources.total_tokens == 5 and run.resources.limit_reason == "limit_exceeded:total_tokens"
    assert run.steps == () and run.resources.tool_call_count == 0


def test_worker_usage_present_enforces_budget_and_absence_never_invents_tokens() -> None:
    class Chat:
        def __init__(self, metadata: dict[str, int]) -> None:
            self.metadata = metadata

        def invoke(self, messages: list[Any]) -> AIMessage:
            metadata = dict(self.metadata)
            if metadata and "total_tokens" not in metadata:
                metadata["total_tokens"] = metadata.get("input_tokens", 0) + metadata.get("output_tokens", 0)
            return (AIMessage(content=worker_response(), usage_metadata=metadata) if metadata
                    else AIMessage(content=worker_response()))

    present = World([s("S1", "communication", None)])
    present.db.execute("UPDATE runs SET token_budget = 4 WHERE run_id = ?", (present.run_id,))
    present.engine.reasoner_factory = lambda: LangChainReasoner(Chat({"input_tokens": 2, "output_tokens": 3}),
                                                                 "Fake", usage=present.engine.resources.record_usage)
    present.start()

    assert present.run().status is RunStatus.FAILED
    assert present.run().resources.total_tokens == 5
    assert present.run().resources.limit_reason == "limit_exceeded:total_tokens"
    assert present.step("S1").output is None

    absent = World([s("S1", "communication", None)])
    absent.db.execute("UPDATE runs SET token_budget = 1 WHERE run_id = ?", (absent.run_id,))
    absent.engine.reasoner_factory = lambda: LangChainReasoner(Chat({}), "Fake",
                                                                usage=absent.engine.resources.record_usage)
    absent.start()

    assert absent.run().status is RunStatus.SUCCEEDED
    resources = absent.run().resources
    assert resources.llm_call_count == 1 and resources.token_usage_available is False
    assert resources.input_tokens is None and resources.output_tokens is None and resources.total_tokens is None
    assert any(event.event_type == "resource.usage" and event.payload["available"] is False
               for event in absent.audit.list(run_id=absent.run_id))


def test_replanner_usage_is_accounted_and_stops_before_replacement() -> None:
    world = World([read_step("S1", "missing")], handlers={"discord.read_channel": recovered_messages})
    world.db.execute("UPDATE runs SET token_budget = 4 WHERE run_id = ?", (world.run_id,))
    model = StructuredModel(replacement(read_step("S2", "atlas-dev")), {"input_tokens": 2, "output_tokens": 3})
    replanner = LangChainReplanner(model, "Fake", usage=world.engine.resources.record_usage)
    world.engine.replanner_factory = lambda: replanner

    world.start()

    assert world.run().resources.total_tokens == 5
    assert world.run().resources.replan_count == 1
    assert world.run().resources.limit_reason == "limit_exceeded:total_tokens"
    assert world.run().status is RunStatus.FAILED and all(step.key != "S2" for step in world.run().steps)
    assert world.run().replans[0].status == "failed"


def concurrent_services(max_runs: int = 2):
    registry = ToolRegistry()
    registry.register("discord.post_message", lambda args, context: ToolResult(
        {"message_id": "m1", "channel": "#atlas-dev"}, "Posted"))
    registry.register_connector("discord", lambda: ConnectorState("discord", True, "test bot"))

    class Generator:
        def generate(self, request: Any) -> PlanDraft:
            return PlanDraft(summary="Post once", steps=[PlanStepDraft(
                key="S1", title="Post", agent="communication", tool="discord.post_message",
                args={"channel": "atlas-dev", "content": "Hello"}, expected_outcome="Posted")])

    services = AppServices.create(Database.in_memory(), generator_factory=lambda: Generator(), llm_status=lambda: {},
                                  registry=registry, synchronous=True,
                                  resource_settings=BudgetSettings(max_active_runs=max_runs))
    owner = services.profiles.create("Maya", Role.MEMBER)
    runs = [services.planning.submit_goal(owner, "Post") for _ in range(3)]
    return services, owner, runs


def approve(services: AppServices, owner: Any, run_id: str) -> None:
    approval = services.approvals.list(run_id=run_id, status="pending")[0]
    services.engine.decide(owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)


def test_concurrent_run_cap_queues_and_release_admits_without_stranding() -> None:
    services, owner, runs = concurrent_services(2)
    first = services.engine.start(owner, runs[0].run_id)
    second = services.engine.start(owner, runs[1].run_id)
    queued = services.engine.start(owner, runs[2].run_id)

    assert first.status is RunStatus.WAITING_FOR_APPROVAL and second.status is RunStatus.WAITING_FOR_APPROVAL
    assert queued.status is RunStatus.QUEUED and queued.resources.queue_requested_at is not None
    assert queued.resources.tool_call_count == 0

    approve(services, owner, runs[0].run_id)

    admitted = services.planning.get_run(runs[2].run_id)
    assert admitted.status is RunStatus.WAITING_FOR_APPROVAL and admitted.resources.queue_requested_at is None
    assert admitted.resources.tool_call_count == 0
    approve(services, owner, runs[1].run_id)
    approve(services, owner, runs[2].run_id)
    assert all(services.planning.get_run(run.run_id).status is RunStatus.SUCCEEDED for run in runs)
    assert all(services.planning.get_run(run.run_id).resources.tool_call_count == 1 for run in runs)


def test_queued_cancellation_does_not_consume_a_slot_or_execute() -> None:
    services, owner, runs = concurrent_services(1)
    services.engine.start(owner, runs[0].run_id)
    queued = services.engine.start(owner, runs[1].run_id)
    assert queued.status is RunStatus.QUEUED

    cancelled = services.engine.cancel(owner, runs[1].run_id)
    approve(services, owner, runs[0].run_id)

    assert cancelled.status is RunStatus.CANCELLED
    assert services.planning.get_run(runs[1].run_id).status is RunStatus.CANCELLED
    assert services.approvals.list(run_id=runs[1].run_id) == []
    assert services.planning.get_run(runs[1].run_id).resources.tool_call_count == 0


def test_limit_checkpoint_prevents_any_tool_invocation() -> None:
    attempts: list[int] = []
    world = World([s("S1", "file_data", "files.search", {"query": "notes"})],
                  handlers={"files.search": lambda args, context: attempts.append(1)})
    world.db.execute("UPDATE runs SET active_time_limit_seconds = 1, active_time_ms = 1000 WHERE run_id = ?",
                     (world.run_id,))

    world.start()

    assert attempts == [] and world.run().resources.limit_reason == "limit_exceeded:active_time"
    assert world.run().status is RunStatus.FAILED and world.run().resources.tool_call_count == 0


def test_active_accounting_excludes_approval_wait_and_reloads() -> None:
    now = [datetime(2026, 12, 6, 10, tzinfo=UTC)]
    world = World([s("S1", "communication", "discord.post_message", {"channel": "atlas-dev", "content": "Hello"})])
    world.engine.resources.clock = lambda: now[0]
    world.start()
    now[0] += timedelta(minutes=30)
    approval = world.pending_approval()
    world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)
    now[0] += timedelta(seconds=2)
    world.engine.resources.pause_active(world.run_id)

    resources = world.run().resources
    assert resources.active_time_ms < 3_000 and resources.tool_call_count == 1
    reloaded = world.engine.planning.get_run(world.run_id)
    assert reloaded.resources == resources
    assert world.engine._active_run_count() == 0


def test_real_v6_database_migrates_to_v7_with_defaults_and_null_usage(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "resource-v6.sqlite3"
    with monkeypatch.context() as context:
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:6])
        legacy = Database(str(path))
        assert legacy.schema_version() == 6
        legacy.execute("INSERT INTO profiles(profile_id,display_name,role,created_at) VALUES('p1','Maya','member','t')")
        legacy.execute("""INSERT INTO runs(run_id,profile_id,goal_text,status,created_at,updated_at)
                          VALUES('r1','p1','Preserve resources','PLAN_READY','t','t')""")
        legacy.close()

    migrated = Database(str(path))

    assert migrated.schema_version() == len(MIGRATIONS)  # migrates all the way to the latest schema
    row = migrated.query_one("SELECT * FROM runs WHERE run_id = 'r1'")
    assert row["goal_text"] == "Preserve resources"
    assert row["active_time_limit_seconds"] == 600 and row["tool_call_limit"] == 30
    assert row["token_budget"] == 100_000 and row["tool_call_count"] == 0 and row["replan_count"] == 0
    assert row["input_tokens"] is None and row["output_tokens"] is None and row["total_tokens"] is None
    assert row["token_usage_available"] == 0 and row["limit_reason"] is None
    migrated.close()


def test_resource_settings_are_additive_admin_only_and_apply_to_new_runs() -> None:
    application = App()
    defaults = application.settings()["resources"]
    assert defaults == {"active_time_limit_seconds": 600, "tool_call_limit": 30,
                        "token_budget": 100_000, "max_active_runs": 3}

    response = application.post("/api/settings/resources", {
        "active_time_limit_seconds": 120, "tool_call_limit": 7, "token_budget": 999, "max_active_runs": 2})

    assert response.status_code == 200, response.text
    assert response.json()["data"]["settings"]["resources"]["tool_call_limit"] == 7
    assert application.services.engine.max_active_runs == 2
    assert application.services.planning.budgets.token_budget == 999
    member = application.profile("Maya", "member")
    denied = application.post("/api/settings/resources", {
        "active_time_limit_seconds": 120, "tool_call_limit": 7, "token_budget": 999, "max_active_runs": 2}, member)
    assert denied.status_code == 403


def test_usage_metadata_parser_supports_provider_shapes_and_absence() -> None:
    gemini = AIMessage(content="x", usage_metadata={"input_tokens": 2, "output_tokens": 3, "total_tokens": 5})
    openai = AIMessage(content="x", response_metadata={"token_usage": {"prompt_tokens": 4, "completion_tokens": 5,
                                                                         "total_tokens": 9}})
    assert usage_from_response(gemini) == TokenUsage(2, 3, 5)
    assert usage_from_response(openai) == TokenUsage(4, 5, 9)
    assert usage_from_response(AIMessage(content="x")) is None
