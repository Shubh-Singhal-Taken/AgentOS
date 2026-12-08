"""W02 typed goal interpretation, validation, clarification, persistence and provider integration."""
from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from agentos import db as db_module
from agentos.app import PROFILE_HEADER, TOKEN_HEADER, Settings, create_app
from agentos.audit import AuditLog
from agentos.catalog import default_catalog
from agentos.db import Database
from agentos.governance import Policy, Role
from agentos.llm import providers
from agentos.llm.generator import build_messages
from agentos.llm.interpreter import LangChainGoalInterpreter, build_interpretation_messages
from agentos.llm.providers import LlmSettings
from agentos.migrations import MIGRATIONS
from agentos.orchestration.goal import (
    Ambiguity, Channel, Constraint, Entity, ExpectedOutcome, GoalInterpretation, InterpretationInvalid,
    InterpretationRequest, MissingInformation, Person, Provenance, TimeReference, validate_interpretation,
)
from agentos.orchestration.plan import PlanDraft, PlanStepDraft
from agentos.orchestration.planner import PlanRequest, PlanningService
from agentos.orchestration.states import RunStatus
from agentos.profiles import ProfileStore
from agentos.services import AppServices
from test_executor import World, s, worker_response

GOAL = "Schedule a 30 minute Atlas sync with Alex and Sam next week in #atlas-dev, then email the agenda"
LOCAL_TIME = "2026-12-06T10:00+05:30"
TOKEN = "t" * 64


def provenance(raw: str, source: str = "goal", index: int | None = None) -> Provenance:
    return Provenance(source=source, raw=raw, clarification_index=index)


def rich_interpretation() -> GoalInterpretation:
    return GoalInterpretation(
        intent="Schedule an Atlas sync and circulate its agenda",
        people=[Person(name="Alex", provenance=provenance("Alex")),
                Person(name="Sam", provenance=provenance("Sam"))],
        times=[TimeReference(start=datetime.fromisoformat("2026-12-07T09:00:00+05:30"),
                             end=datetime.fromisoformat("2026-12-07T09:30:00+05:30"), timezone="Asia/Kolkata",
                             provenance=provenance("next week"))],
        channels=[Channel(name="atlas-dev", kind="slack", provenance=provenance("#atlas-dev"))],
        constraints=[Constraint(description="Keep the meeting to 30 minutes", kind="duration",
                                provenance=provenance("30 minute"))],
        entities=[Entity(kind="project", value="Atlas", provenance=provenance("Atlas"))],
        expected_outcomes=[ExpectedOutcome(description="Email the agenda", kind="message",
                                           provenance=provenance("email the agenda"))],
        interpreted_by="fake-interpreter",
    )


class ScriptedInterpreter:
    def __init__(self, outcomes: Sequence[Any]) -> None:
        self.outcomes = list(outcomes)
        self.requests: list[InterpretationRequest] = []

    def interpret(self, request: InterpretationRequest) -> GoalInterpretation:
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class StaticGenerator:
    def __init__(self) -> None:
        self.requests: list[PlanRequest] = []

    def generate(self, request: PlanRequest) -> PlanDraft:
        self.requests.append(request)
        return PlanDraft(summary="Read the channel", steps=[
            PlanStepDraft(key="S1", title="Read #atlas-dev", agent="communication", tool="discord.read_channel",
                          args={"channel": "atlas-dev"}, expected_outcome="Messages")])


def planning_with(outcomes: Sequence[Any]):
    db = Database.in_memory()
    audit = AuditLog(db)
    interpreter = ScriptedInterpreter(outcomes)
    generator = StaticGenerator()
    planning = PlanningService(db, audit, default_catalog(), Policy.default(), lambda: generator,
                               interpreter_factory=lambda: interpreter)
    profiles = ProfileStore(db)
    return planning, interpreter, generator, audit, profiles


def ambiguous_person() -> GoalInterpretation:
    return GoalInterpretation(
        intent="Schedule a meeting", resolution_status="needs_clarification",
        ambiguities=[Ambiguity(kind="person", subject="Alex", question="Which Alex do you mean?",
                               provenance=provenance("Alex"))], interpreted_by="fake-interpreter")


def missing_time() -> GoalInterpretation:
    return GoalInterpretation(
        intent="Schedule a meeting", resolution_status="needs_clarification",
        missing_information=[MissingInformation(kind="time", description="The meeting time is required",
                                                question="What time should the meeting start?")],
        interpreted_by="fake-interpreter")


def resolved_after_answers() -> GoalInterpretation:
    return GoalInterpretation(
        intent="Schedule a meeting with Alex Kim",
        people=[Person(name="Alex Kim", provenance=provenance("Alex Kim", "clarification", 1))],
        times=[TimeReference(start=datetime.fromisoformat("2026-12-08T10:00:00+05:30"), timezone="Asia/Kolkata",
                             provenance=provenance("10:00", "clarification", 2))],
        interpreted_by="fake-interpreter")


def test_valid_extraction_covers_all_typed_categories_and_provenance() -> None:
    result = validate_interpretation(rich_interpretation(), GOAL, ())
    assert [person.name for person in result.people] == ["Alex", "Sam"]
    assert result.times[0].timezone == "Asia/Kolkata" and result.times[0].start.utcoffset() is not None
    assert result.channels[0].name == "atlas-dev"
    assert result.constraints[0].kind == "duration"
    assert result.entities[0].value == "Atlas"
    assert result.expected_outcomes[0].kind == "message"
    assert result.resolution_status == "resolved" and result.clarification_round == 0
    assert result.channels[0].provenance.raw == "#atlas-dev"
    assert len(result.model_dump_json()) <= 12_000


@pytest.mark.parametrize("kind,subject,question", [
    ("person", "Alex", "Which Alex?"),
    ("time", "next week", "Which day and time next week?"),
    ("channel", "#atlas-dev", "Which workspace channel is meant?"),
])
def test_required_people_time_and_channel_ambiguities_need_clarification(kind: str, subject: str,
                                                                         question: str) -> None:
    interpretation = GoalInterpretation(
        intent="Clarify the request", resolution_status="needs_clarification",
        ambiguities=[Ambiguity(kind=kind, subject=subject, question=question, provenance=provenance(subject))])
    result = validate_interpretation(interpretation, GOAL, ())
    assert result.required_question() == question
    assert result.ambiguities[0].resolution == "unresolved"


def test_required_missing_information_has_a_question_and_inconsistent_status_is_rejected() -> None:
    missing = GoalInterpretation(
        intent="Post an update", resolution_status="needs_clarification",
        missing_information=[MissingInformation(kind="channel", description="No target channel was provided",
                                                question="Which channel should receive it?")])
    assert validate_interpretation(missing, "Post the update", ()).required_question() == (
        "Which channel should receive it?")
    with pytest.raises(InterpretationInvalid, match="resolution_status"):
        validate_interpretation(missing.model_copy(update={"resolution_status": "resolved"}), "Post the update", ())


def test_schema_rejects_naive_times_and_unknown_timezones() -> None:
    with pytest.raises(ValidationError):
        TimeReference(start=datetime.fromisoformat("2026-12-08T10:00:00"), provenance=provenance("next week"))
    with pytest.raises(ValidationError):
        TimeReference(timezone="not a timezone", provenance=provenance("next week"))


def test_schema_valid_but_invented_values_are_rejected_without_echoing_them() -> None:
    incorrect = rich_interpretation()
    incorrect.people[0].name = "Mallory"
    with pytest.raises(InterpretationInvalid) as caught:
        validate_interpretation(incorrect, GOAL, ())
    assert "grounded" in str(caught.value) and "Mallory" not in str(caught.value)


def test_malformed_interpretation_gets_one_retry_then_planning_consumes_it() -> None:
    planning, interpreter, generator, audit, profiles = planning_with([{"not": "an interpretation"},
                                                                       rich_interpretation()])
    run = planning.submit_goal(profiles.create("Maya", Role.MEMBER), GOAL)
    assert run.status is RunStatus.PLAN_READY
    assert len(interpreter.requests) == 2 and interpreter.requests[1].previous_errors
    assert generator.requests[0].interpretation == run.interpretation
    validated = next(event for event in audit.list(run_id=run.run_id)
                     if event.event_type == "interpretation.validated")
    audit_text = json.dumps(validated.payload)
    assert "Alex" not in audit_text and "atlas-dev" not in audit_text and "agenda" not in audit_text


def test_incorrect_interpretation_retries_and_twice_invalid_never_reaches_the_planner() -> None:
    incorrect = rich_interpretation()
    incorrect.channels[0].name = "invented-channel"
    planning, interpreter, generator, _, profiles = planning_with([incorrect, {"still": "wrong"}])
    run = planning.submit_goal(profiles.create("Maya", Role.MEMBER), GOAL)
    assert run.status is RunStatus.FAILED and run.error_class == "interpretation_invalid"
    assert len(interpreter.requests) == 2 and generator.requests == []
    assert run.interpretation is None
    assert all("invented-channel" not in error for error in run.errors)


def test_clarification_rebuilds_from_goal_and_all_answers_then_persists_and_reloads() -> None:
    planning, interpreter, generator, _, profiles = planning_with([
        ambiguous_person(), missing_time(), resolved_after_answers()])
    member = profiles.create("Maya", Role.MEMBER)
    asked = planning.submit_goal(member, "Meet Alex")
    assert asked.status is RunStatus.CLARIFYING and generator.requests == []
    asked = planning.answer_clarification(member, asked.run_id, "Alex Kim")
    assert asked.status is RunStatus.CLARIFYING
    answered = planning.answer_clarification(member, asked.run_id, "10:00 on 2026-12-08 +05:30")
    assert answered.status is RunStatus.PLAN_READY
    assert interpreter.requests[2].goal == "Meet Alex"
    assert interpreter.requests[2].clarifications == (("Which Alex do you mean?", "Alex Kim"),
                                                       ("What time should the meeting start?",
                                                        "10:00 on 2026-12-08 +05:30"))
    assert answered.interpretation is not None and answered.interpretation.clarification_round == 2
    reloaded = planning.get_run(answered.run_id)
    assert reloaded is not None and reloaded.interpretation == answered.interpretation
    assert reloaded.interpretation.people[0].provenance.source == "clarification"


def test_real_v4_database_migrates_to_v5_without_losing_its_run(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "legacy-v4.sqlite3"
    with monkeypatch.context() as context:
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:4])
        legacy = Database(str(path))
        assert legacy.schema_version() == 4
        legacy.execute("INSERT INTO profiles(profile_id,display_name,role,created_at) VALUES('p1','Maya','member','t')")
        legacy.execute("""INSERT INTO runs(run_id,profile_id,goal_text,status,created_at,updated_at)
                          VALUES('r1','p1','Preserve this goal','PLAN_READY','t','t')""")
        legacy.close()
    monkeypatch.setattr(db_module, "MIGRATIONS", MIGRATIONS[:5])  # pin this test to its original v4-to-v5 assertion
    migrated = Database(str(path))
    assert migrated.schema_version() == 5
    row = migrated.query_one("SELECT goal_text, interpretation_json FROM runs WHERE run_id='r1'")
    assert row["goal_text"] == "Preserve this goal" and row["interpretation_json"] is None
    migrated.close()


def test_api_is_additively_compatible_and_serializes_the_interpretation() -> None:
    interpreter = ScriptedInterpreter([rich_interpretation()])
    generator = StaticGenerator()
    services = AppServices.create(Database.in_memory(), generator_factory=lambda: generator,
                                  llm_status=lambda: {"configured": True}, interpreter_factory=lambda: interpreter)
    client = TestClient(create_app(Settings(token=TOKEN, port=0), services))
    profile = client.post("/api/profiles", json={"display_name": "Maya", "role": "member"},
                          headers={TOKEN_HEADER: TOKEN}).json()["data"]
    headers = {TOKEN_HEADER: TOKEN, PROFILE_HEADER: profile["profile_id"]}
    response = client.post("/api/runs", json={"goal_text": GOAL}, headers=headers)
    assert response.status_code == 201, response.text
    run = response.json()["data"]
    assert run["status"] == "PLAN_READY" and run["steps"][0]["key"] == "S1"
    assert run["interpretation"]["people"][0]["name"] == "Alex"
    fetched = client.get(f"/api/runs/{run['run_id']}", headers=headers).json()["data"]
    assert fetched["interpretation"] == run["interpretation"]


def test_planner_prompt_contains_bounded_interpretation_context() -> None:
    interpretation = validate_interpretation(rich_interpretation(), GOAL, ())
    request = PlanRequest(GOAL, (), (), (), LOCAL_TIME, interpretation=interpretation)
    messages = build_messages(request)
    assert "<goal_interpretation>" in messages[1].content
    assert '"resolution_status":"resolved"' in messages[1].content
    assert "atlas-dev" in messages[1].content


def test_specialized_worker_receives_the_persisted_interpretation() -> None:
    class RecordingReasoner:
        def __init__(self) -> None:
            self.requests: list[Any] = []

        def run(self, request: Any) -> str:
            self.requests.append(request)
            return worker_response()

    interpretation = validate_interpretation(rich_interpretation(), GOAL, ())
    world = World([s("S1", "communication", None)])
    world.db.execute("UPDATE runs SET interpretation_json = ? WHERE run_id = ?",
                     (interpretation.model_dump_json(), world.run_id))
    reasoner = RecordingReasoner()
    world.engine.reasoner_factory = lambda: reasoner
    world.start()
    assert reasoner.requests[0].interpretation == interpretation
    assert world.step("S1").status == "succeeded"


def test_production_provider_factory_builds_the_interpreter_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    class Structured:
        def invoke(self, messages: list[Any]) -> GoalInterpretation:
            seen["messages"] = messages
            return rich_interpretation()

    class Model:
        def with_structured_output(self, schema: Any, method: str | None = None,
                                include_raw: bool = False) -> Structured:
            seen["schema"] = schema
            seen["method"] = method
            return Structured()

    monkeypatch.setattr(providers, "build_chat_model", lambda settings, secret: (Model(), ("fake-key",)))
    settings = LlmSettings(provider="gemini", model="fake-model", ollama_base_url="")
    interpreter = providers.interpreter_factory(lambda: settings, lambda name: "fake-key")()
    result = interpreter.interpret(InterpretationRequest(GOAL, (("Which Alex?", "Alex Kim"),), LOCAL_TIME))
    assert isinstance(interpreter, LangChainGoalInterpreter)
    assert seen["schema"] is GoalInterpretation and seen["method"] is None
    assert "Clarification 1 answer: Alex Kim" in seen["messages"][1].content
    assert result.interpreted_by == "Gemini (fake-model)"


def test_production_interpreter_marks_wrong_structured_results_as_retryable() -> None:
    class Structured:
        def invoke(self, messages: list[Any]) -> dict[str, str]:
            return {"wrong": "shape"}

    class Model:
        def with_structured_output(self, schema: Any, method: str | None = None,
                                include_raw: bool = False) -> Structured:
            return Structured()

    interpreter = LangChainGoalInterpreter(Model(), "Fake provider")
    with pytest.raises(InterpretationInvalid):
        interpreter.interpret(InterpretationRequest(GOAL, (), LOCAL_TIME))


def test_interpreter_prompt_includes_all_clarifications_and_bounded_repair_errors() -> None:
    request = InterpretationRequest(GOAL, (("Which Alex?", "Alex Kim"), ("What time?", "10:00")), LOCAL_TIME,
                                    ("people.0: invalid",))
    messages = build_interpretation_messages(request)
    assert "Clarification 1 answer: Alex Kim" in messages[1].content
    assert "Clarification 2 answer: 10:00" in messages[1].content
    assert "people.0: invalid" in messages[1].content
