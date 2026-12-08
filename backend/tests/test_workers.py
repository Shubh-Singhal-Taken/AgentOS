"""Specialized worker selection, role contracts and validation. All model responses are synthetic."""
import json
from typing import Any

import pytest

from agentos.catalog import default_catalog
from agentos.llm.reasoner import build_reasoning_messages
from agentos.orchestration.planner import LlmUnavailable
from agentos.orchestration.reasoning import ReasoningRequest
from agentos.orchestration.workers import (
    WORKER_DEFINITIONS,
    WorkerOutputError,
    WorkerRegistry,
    WorkerSelectionError,
    WorkerToolError,
)


class FakeReasoner:
    def __init__(self, outcome: str | Exception) -> None:
        self.outcome = outcome
        self.requests: list[ReasoningRequest] = []

    def run(self, request: ReasoningRequest) -> str:
        self.requests.append(request)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def response(**overrides: Any) -> str:
    value: dict[str, Any] = {"summary": "Prepared a test answer.", "content": "Test answer", "fields": {}}
    value.update(overrides)
    return json.dumps(value)


def request(agent: str = "communication", required_fields: tuple[str, ...] = ()) -> ReasoningRequest:
    return ReasoningRequest("Test goal", agent, "Test step", "A useful answer", (), "2026-12-06T10:00+05:30",
                            required_fields)


def test_registry_selects_every_supported_agent_with_its_own_schema_and_instructions() -> None:
    fake = FakeReasoner(response())
    registry = WorkerRegistry(lambda: fake)

    assert {d.name for d in registry.definitions()} == {"communication", "scheduler", "file_data", "research", "memory"}
    for definition in WORKER_DEFINITIONS:
        execution = registry.select(definition.name).run(request(definition.name))
        assert isinstance(execution.result, definition.result_model)
        assert execution.output == "Test answer"
        prepared = fake.requests[-1]
        assert f"{definition.label} responsibilities" in prepared.worker_instructions
        assert prepared.output_schema is not None
        assert prepared.output_schema["title"] == definition.result_model.__name__


def test_static_allowlists_cover_exactly_the_catalog_tools_owned_by_each_agent() -> None:
    expected: dict[str, set[str]] = {definition.name: set() for definition in WORKER_DEFINITIONS}
    for spec in default_catalog():
        expected[spec.agent].add(spec.name)

    assert {definition.name: definition.allowed_tools for definition in WORKER_DEFINITIONS} == {
        name: frozenset(tools) for name, tools in expected.items()}
    research = WorkerRegistry(lambda: FakeReasoner(response())).select("research")
    research.ensure_tool_allowed("web.search")
    with pytest.raises(WorkerToolError, match="not allowed"):
        research.ensure_tool_allowed("gmail.send")
    with pytest.raises(WorkerSelectionError, match="supervisor"):
        WorkerRegistry(lambda: FakeReasoner(response())).select("supervisor")


def test_required_fields_are_validated_and_keep_their_downstream_dictionary_shape() -> None:
    start, end = "2026-12-08T10:00:00+05:30", "2026-12-08T10:30:00+05:30"
    fake = FakeReasoner(response(fields={"start": start, "end": end}, slots=[{"start": start, "end": end}]))
    worker = WorkerRegistry(lambda: fake).select("scheduler")

    execution = worker.run(request("scheduler", ("start", "end")))

    assert execution.output == {"start": start, "end": end}
    assert execution.result.slots[0].start.isoformat() == start


@pytest.mark.parametrize("raw", [
    "",
    "plain text instead of JSON",
    "{}",
    response(content=""),
    response(unexpected="not in the schema"),
])
def test_empty_malformed_or_schema_invalid_output_is_rejected(raw: str) -> None:
    worker = WorkerRegistry(lambda: FakeReasoner(raw)).select("communication")

    with pytest.raises(WorkerOutputError):
        worker.run(request())


def test_missing_downstream_field_is_an_honest_validation_error() -> None:
    worker = WorkerRegistry(lambda: FakeReasoner(response())).select("communication")

    with pytest.raises(WorkerOutputError, match="agenda") as caught:
        worker.run(request(required_fields=("agenda",)))

    assert "Nothing was sent" in str(caught.value)


def test_research_findings_must_have_a_source_url() -> None:
    raw = response(findings=[{"claim": "Unsupported claim", "source_urls": []}])
    worker = WorkerRegistry(lambda: FakeReasoner(raw)).select("research")

    with pytest.raises(WorkerOutputError, match="source_urls"):
        worker.run(request("research"))


def test_scheduler_rejects_a_slot_whose_end_is_not_after_its_start() -> None:
    moment = "2026-12-08T10:00:00+05:30"
    worker = WorkerRegistry(lambda: FakeReasoner(response(slots=[{"start": moment, "end": moment}]))).select("scheduler")

    with pytest.raises(WorkerOutputError, match="later than start"):
        worker.run(request("scheduler"))


def test_provider_failures_remain_provider_failures_not_validation_successes() -> None:
    worker = WorkerRegistry(lambda: FakeReasoner(LlmUnavailable("offline"))).select("memory")

    with pytest.raises(LlmUnavailable, match="offline"):
        worker.run(request("memory"))


def test_reasoner_prompt_contains_the_role_contract_and_json_schema() -> None:
    fake = FakeReasoner(response())
    worker = WorkerRegistry(lambda: fake).select("file_data")
    worker.run(request("file_data"))
    prepared = fake.requests[0]

    messages = build_reasoning_messages(prepared)

    assert "File & Data responsibilities" in messages[0].content
    assert '"title":"FileDataResult"' in messages[1].content
    assert "Use fields for every value later steps reference" in messages[1].content
