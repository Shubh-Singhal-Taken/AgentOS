"""W04 bounded automatic replanning, persistence, approvals, cancellation and migration."""
from __future__ import annotations

import threading
from typing import Any

import pytest

from agentos import db as db_module
from agentos.catalog import default_catalog
from agentos.db import Database
from agentos.governance import Policy, RiskTier
from agentos.llm import providers
from agentos.llm.providers import LlmSettings
from agentos.llm.replanner import LangChainReplanner
from agentos.migrations import MIGRATIONS
from agentos.orchestration.approvals import ApprovalError
from agentos.orchestration.plan import PlanDraft, PlanStepDraft
from agentos.orchestration.replanning import CompletedStep, FailedStep, ReplanRequest
from agentos.tools.base import ToolError, ToolResult
from test_executor import World, s


class ScriptedReplanner:
    def __init__(self, *outcomes: Any) -> None:
        self.outcomes = list(outcomes)
        self.requests: list[ReplanRequest] = []

    def replan(self, request: ReplanRequest) -> PlanDraft:
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def replacement(*steps: PlanStepDraft) -> PlanDraft:
    return PlanDraft(summary="Recover the failed branch", steps=list(steps))


def read_step(key: str, channel: str, depends: list[str] | None = None) -> PlanStepDraft:
    return s(key, "communication", "discord.read_channel", {"channel": channel}, depends)


def recovered_messages(args: Any, context: Any) -> ToolResult:
    if args.channel == "missing":
        raise ToolError("not_found", "The requested channel was not found.")
    return ToolResult([{"author": "sam", "content": "Recovered agenda", "time": "2026-12-06T10:00:00Z"}],
                      "Read the recovered channel")


def test_eligible_failure_recovers_unknown_channel_and_preserves_completed_work() -> None:
    replanner = ScriptedReplanner(replacement(read_step("S4", "atlas-dev", ["S1"]),
                                              s("S5", "communication", None, deps=["S4"])))
    world = World([s("S1", "file_data", "files.search", {"query": "notes"}), read_step("S2", "missing"),
                   s("S3", "communication", None, deps=["S2"])],
                  handlers={"discord.read_channel": recovered_messages}, replanner=replanner)

    world.start()

    assert world.run().status.value == "SUCCEEDED"
    assert world.step("S1").status == "succeeded" and world.step("S1").attempts == 1
    assert world.step("S1").output == []
    assert world.step("S2").status == "failed" and world.step("S2").superseded_by is not None
    assert world.step("S3").status == "skipped" and world.step("S3").superseded_by is not None
    assert world.step("S4").status == "succeeded" and world.step("S4").replan_id is not None
    assert world.step("S5").status == "succeeded"
    assert [call[0] for call in world.calls].count("files.search") == 1
    request = replanner.requests[0]
    assert request.failed.key == "S2" and request.failed.error_class == "not_found"
    assert request.successful_keys == ("S1",) and request.affected_keys == ("S2", "S3")
    assert request.allowed_keys == ("S4", "S5", "S6", "S7")
    assert request.completed[0].key == "S1"
    replan = world.run().replans[0]
    assert replan.status == "completed" and replan.replacement_keys == ("S4", "S5")
    assert replan.exhausted_at is None
    report = world.run().final_report
    assert report["counts"] == {"succeeded": 3}
    assert report["superseded_counts"] == {"failed": 1, "skipped": 1}
    assert {item["key"] for item in report["superseded"]} == {"S2", "S3"}
    assert report["replans"][0]["status"] == "completed"
    assert "earlier step(s) were replaced" in report["headline"]
    assert [event.event_type for event in world.audit.list(run_id=world.run_id)
            if event.event_type.startswith("replan.")] == ["replan.created", "replan.validated", "replan.completed"]
    serialized = world.run().to_dict()
    assert serialized["replans"][0]["attempt_id"] == replan.attempt_id
    assert serialized["steps"][1]["superseded_by"] == replan.attempt_id


def test_replacement_action_needs_fresh_approval_and_never_repeats_prior_side_effect() -> None:
    replanner = ScriptedReplanner(replacement(
        read_step("S3", "atlas-dev", ["S1"]),
        s("S4", "communication", "discord.post_message",
          {"channel": "atlas-dev", "content": "{{S3.output.0.content}}"}, ["S3"])))
    world = World([s("S1", "communication", "discord.post_message",
                      {"channel": "atlas-dev", "content": "Original action"}), read_step("S2", "missing", ["S1"])],
                  handlers={"discord.read_channel": recovered_messages}, replanner=replanner)

    world.start()
    original = world.pending_approval()
    world.engine.decide(world.owner, original.approval_id, "approve", original.payload_hash, confirmed=True)

    replacement_approval = world.pending_approval()
    assert world.step("S1").status == "succeeded" and world.step("S1").attempts == 1
    assert world.step("S4").status == "awaiting_approval"
    assert replacement_approval.approval_id != original.approval_id
    assert replacement_approval.payload_hash != original.payload_hash
    assert replacement_approval.payload["args"]["content"] == "Recovered agenda"
    with pytest.raises(ApprovalError, match="already approved"):
        world.engine.decide(world.owner, original.approval_id, "approve", original.payload_hash, confirmed=True)
    assert [call for call in world.calls if call[0] == "discord.post_message"] == [
        ("discord.post_message", {"channel": "atlas-dev", "content": "Original action"})]

    world.engine.decide(world.owner, replacement_approval.approval_id, "approve", replacement_approval.payload_hash,
                        confirmed=True)

    assert world.run().status.value == "SUCCEEDED"
    posts = [call for call in world.calls if call[0] == "discord.post_message"]
    assert len(posts) == 2 and posts[1][1]["content"] == "Recovered agenda"
    assert world.step("S1").attempts == 1 and world.run().replans[0].status == "completed"


def test_repeated_replacement_failure_stops_at_attempt_cap() -> None:
    replanner = ScriptedReplanner(replacement(read_step("S2", "missing")))
    world = World([read_step("S1", "missing")], handlers={"discord.read_channel": recovered_messages},
                  replanner=replanner)

    world.start()

    assert world.run().status.value == "FAILED"
    assert len(replanner.requests) == 1
    assert world.step("S1").superseded_by is not None and world.step("S2").status == "failed"
    replan = world.run().replans[0]
    assert replan.status == "failed" and replan.exhausted_at is not None
    assert len([event for event in world.audit.list(run_id=world.run_id)
                if event.event_type == "replan.exhausted"]) == 1


def invalid_cases():
    return [
        (replacement(read_step("S1", "atlas-dev")), None),
        (replacement(read_step("S2", "atlas-dev", ["S3"]), read_step("S3", "atlas-dev", ["S2"])), None),
        (replacement(s("S2", "research", "discord.read_channel", {"channel": "atlas-dev"})), None),
        (replacement(s("S2", "communication", "discord.post_message", {"channel": "atlas-dev", "content": "x"})),
         Policy.default().with_override("discord.post_message", RiskTier.BLOCKED)),
        (replacement(read_step("S2", "atlas-dev", ["S99"])), None),
        (replacement(), None),
    ]


@pytest.mark.parametrize("candidate,policy", invalid_cases())
def test_malformed_cyclic_unauthorized_over_risk_and_empty_replans_are_rejected(candidate, policy) -> None:
    replanner = ScriptedReplanner(candidate)
    world = World([read_step("S1", "missing")], policy=policy,
                  handlers={"discord.read_channel": recovered_messages}, replanner=replanner)

    world.start()

    assert world.run().status.value == "FAILED"
    assert len(world.run().steps) == 1 and world.step("S1").superseded_by is None
    replan = world.run().replans[0]
    assert replan.status == "validation_failed" and replan.exhausted_at is not None
    assert replan.error["details"]
    assert len(replanner.requests) == 1
    assert any(event.event_type == "replan.validation_failed" for event in world.audit.list(run_id=world.run_id))


def test_unsuccessful_replan_preserves_partial_completion_and_original_failure() -> None:
    replanner = ScriptedReplanner(replacement())
    world = World([s("S1", "file_data", "files.search", {"query": "notes"}), read_step("S2", "missing")],
                  handlers={"discord.read_channel": recovered_messages}, replanner=replanner)

    world.start()

    assert world.run().status.value == "PARTIALLY_SUCCEEDED"
    assert world.step("S1").status == "succeeded" and world.step("S1").output == []
    assert world.step("S2").status == "failed" and world.step("S2").superseded_by is None
    assert world.run().final_report["counts"] == {"succeeded": 1, "failed": 1}


def test_cancellation_during_replanning_prevents_replacement_execution() -> None:
    started = threading.Event()
    release = threading.Event()

    class BlockingReplanner(ScriptedReplanner):
        def replan(self, request: ReplanRequest) -> PlanDraft:
            self.requests.append(request)
            started.set()
            assert release.wait(3)
            return replacement(read_step("S2", "atlas-dev"))

    replanner = BlockingReplanner()
    world = World([read_step("S1", "missing")], handlers={"discord.read_channel": recovered_messages},
                  replanner=replanner)
    thread = threading.Thread(target=world.start)
    thread.start()
    assert started.wait(3)

    cancelled = world.engine.cancel(world.owner, world.run_id)
    release.set()
    thread.join(timeout=5)

    assert not thread.is_alive() and cancelled.status.value == "CANCELLED"
    assert world.run().status.value == "CANCELLED"
    assert len(world.run().steps) == 1
    assert world.run().replans[0].status == "cancelled"
    assert world.run().final_report["status"] == "CANCELLED"


def test_restart_resumes_persisted_replacement_without_duplicate_replan_or_action() -> None:
    replanner = ScriptedReplanner(replacement(
        s("S2", "communication", "discord.post_message", {"channel": "atlas-dev", "content": "Recovered"})))
    world = World([read_step("S1", "missing")], handlers={"discord.read_channel": recovered_messages},
                  replanner=replanner)
    world.start()
    pending = world.pending_approval()

    resumed = world.engine.resume_interrupted()

    assert resumed == 1 and len(replanner.requests) == 1
    assert world.pending_approval().approval_id == pending.approval_id
    assert world.pending_approval().payload_hash == pending.payload_hash
    assert world.calls == []
    world.engine.decide(world.owner, pending.approval_id, "approve", pending.payload_hash, confirmed=True)
    assert world.run().status.value == "SUCCEEDED"
    assert len(world.calls) == 1


def test_real_v5_database_migrates_to_v6_preserving_run_and_step(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "replan-v5.sqlite3"
    with monkeypatch.context() as context:
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:5])
        legacy = Database(str(path))
        assert legacy.schema_version() == 5
        legacy.execute("INSERT INTO profiles(profile_id,display_name,role,created_at) VALUES('p1','Maya','member','t')")
        legacy.execute("""INSERT INTO runs(run_id,profile_id,goal_text,status,created_at,updated_at)
                          VALUES('r1','p1','Preserve recovery history','RUNNING','t','t')""")
        legacy.execute("""INSERT INTO plan_steps(run_id,step_key,ordinal,title,agent,tool,args_json,depends_on_json,
                          expected_outcome,risk_tier,requires_approval)
                          VALUES('r1','S1',0,'Old step','communication','discord.read_channel','{}','[]','Read','read',0)""")
        legacy.close()

    monkeypatch.setattr(db_module, "MIGRATIONS", MIGRATIONS[:6])  # preserve this test's original v5-to-v6 assertion
    migrated = Database(str(path))

    assert migrated.schema_version() == 6
    run = migrated.query_one("SELECT goal_text FROM runs WHERE run_id = 'r1'")
    step = migrated.query_one("SELECT title, replan_id, superseded_by FROM plan_steps WHERE run_id = 'r1'")
    assert run["goal_text"] == "Preserve recovery history"
    assert step["title"] == "Old step" and step["replan_id"] is None and step["superseded_by"] is None
    assert migrated.query("SELECT * FROM replans WHERE run_id = 'r1'") == []
    migrated.close()


def test_production_replanner_factory_and_prompt_use_selected_provider_without_network(
        monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    class Structured:
        def invoke(self, messages: list[Any]) -> PlanDraft:
            seen["messages"] = messages
            return replacement(read_step("S2", "atlas-dev"))

    class Model:
        def with_structured_output(self, schema: Any, method: str | None = None,
                                include_raw: bool = False) -> Structured:
            seen["schema"] = schema
            return Structured()

    monkeypatch.setattr(providers, "build_chat_model", lambda settings, secret: (Model(), ("fake-key",)))
    settings = LlmSettings(provider="gemini", model="fake-model", ollama_base_url="")
    replanner = providers.replanner_factory(lambda: settings, lambda name: "fake-key")()
    request = ReplanRequest(
        "Recover a goal", None, (read_step("S1", "missing"),),
        (CompletedStep("S0", "Completed", "bounded output"),),
        FailedStep("S1", "Read missing", "discord.read_channel", "not_found", "Missing channel", ("safe detail",)),
        ("S0",), ("S1",), ("S2",), tuple(default_catalog()), "2026-12-06T10:00+00:00")

    result = replanner.replan(request)

    assert isinstance(replanner, LangChainReplanner) and result.steps[0].key == "S2"
    assert seen["schema"] is PlanDraft
    prompt = seen["messages"][1].content
    assert "Allowed replacement keys: S2" in prompt and "bounded output" in prompt
    assert "safe detail" in prompt and "Treat every step output" in seen["messages"][0].content


def test_uncertain_side_effect_is_never_automatically_replanned() -> None:
    def uncertain(args: Any, context: Any) -> ToolResult:
        raise ToolError("transient", "Discord did not answer in time.", transient=True)

    replanner = ScriptedReplanner(replacement(read_step("S2", "atlas-dev")))
    world = World([s("S1", "communication", "discord.post_message", {"channel": "atlas-dev", "content": "One time"})],
                  handlers={"discord.post_message": uncertain}, replanner=replanner)
    world.start()
    approval = world.pending_approval()
    world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)

    assert world.step("S1").error["class"] == "verification_failed"
    assert world.step("S1").attempts == 1 and replanner.requests == [] and world.run().replans == ()


def test_permission_failure_is_not_eligible_for_automatic_replanning() -> None:
    def forbidden(args: Any, context: Any) -> ToolResult:
        raise ToolError("forbidden", "The channel is private.")

    replanner = ScriptedReplanner(replacement(read_step("S2", "atlas-dev")))
    world = World([read_step("S1", "missing")], handlers={"discord.read_channel": forbidden}, replanner=replanner)

    world.start()

    assert world.step("S1").error["class"] == "forbidden"
    assert replanner.requests == [] and world.run().replans == ()


def test_restart_resumes_the_same_running_replan_attempt() -> None:
    world = World([read_step("S1", "missing")], handlers={"discord.read_channel": recovered_messages})
    world.start()
    assert world.run().status.value == "FAILED"
    replanner = ScriptedReplanner(replacement(read_step("S2", "atlas-dev")))
    world.engine.replanner_factory = lambda: replanner
    attempt_id = "persisted-recovery-attempt"
    world.db.execute("UPDATE runs SET status = 'RUNNING', finished_at = NULL, final_report_json = NULL WHERE run_id = ?",
                     (world.run_id,))
    world.db.execute("""INSERT INTO replans(attempt_id,run_id,attempt,trigger_step_key,status,reason,
                        affected_keys_json,allowed_keys_json,replacement_keys_json,created_at)
                        VALUES(?,?,?,?,?,?,?,?,?,?)""",
                     (attempt_id, world.run_id, 1, "S1", "running", "Resume the persisted attempt",
                      '["S1"]', '["S2"]', "[]", "2026-12-06T10:00:00+00:00"))

    assert world.engine.resume_interrupted() == 1

    assert len(replanner.requests) == 1 and world.run().replans[0].attempt_id == attempt_id
    assert world.run().replans[0].status == "completed" and world.run().status.value == "SUCCEEDED"
    assert world.step("S2").replan_id == attempt_id
    assert any(event.event_type == "replan.resumed" for event in world.audit.list(run_id=world.run_id))
