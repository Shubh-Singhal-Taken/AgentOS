"""W03 registry-wide result schemas and malformed-result execution boundaries. No live connectors are used."""
from __future__ import annotations

import json
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from agentos.catalog import (
    CalendarCreateEventArgs,
    CalendarFreeBusyArgs,
    Catalog,
    DiscordPostArgs,
    DiscordReadArgs,
    FilesMoveArgs,
    FilesPathArgs,
    FilesSearchArgs,
    GitHubCreateIssueArgs,
    GitHubRepoListArgs,
    GmailReadArgs,
    GmailSearchArgs,
    MemorySaveArgs,
    MemorySearchArgs,
    RiskTier,
    SlackListChannelsArgs,
    SlackPostArgs,
    SlackReadArgs,
    ToolSpec,
    WebFetchArgs,
    WebSearchArgs,
    default_catalog,
)
from agentos.tools.base import ToolError, ToolResult
from agentos.tools.files import FileScope, FileTools
from agentos.tools.memory import MemoryTools
from agentos.tools.results import ToolResultInvalid, validate_tool_result
from agentos.tools.web import TavilyClient, WebTools
from test_executor import POST_PLAN, World, s
from test_tools_discord import CTX, FakeDiscord, tools as discord_tools
from test_tools_github import REPO, FakeGitHub, tools as github_tools
from test_tools_google import IST, MONDAY, FakeGoogle, api, compose
from test_tools_google import CalendarTools, GmailTools
from test_tools_memory import setup as memory_setup
from test_tools_slack import FakeSlack, tools as slack_tools

NOW = "2026-12-06T10:00:00+00:00"
REPRESENTATIVE_OUTPUTS: dict[str, Any] = {
    "files.search": [{"path": "D:\\notes\\atlas.md", "name": "atlas.md", "size": 20, "modified": NOW}],
    "files.read": {"path": "D:\\notes\\atlas.md", "name": "atlas.md", "text": "Atlas", "truncated": False,
                   "characters": 5},
    "files.move": {"from": "D:\\notes\\old.md", "to": "D:\\notes\\new.md"},
    "files.delete": {"recycled": "D:\\notes\\old.md"},
    "web.search": [{"title": "Atlas", "url": "https://example.com/atlas", "snippet": "News"}],
    "web.fetch": {"url": "https://example.com/atlas", "text": "Atlas page", "truncated": False},
    "gmail.search": [{"id": "m1", "from": "alex@example.com", "to": "maya@example.com", "subject": "Atlas",
                       "date": "Mon, 30 Nov 2026 10:00:00 +0000", "snippet": "Agenda"}],
    "gmail.read": {"id": "m1", "from": "alex@example.com", "to": "maya@example.com", "cc": "",
                    "subject": "Atlas", "date": "Mon, 30 Nov 2026 10:00:00 +0000", "text": "Agenda"},
    "gmail.draft": {"draft_id": "d1", "message_id": "m1"},
    "gmail.send": {"message_id": "m1", "thread_id": "t1"},
    "calendar.freebusy": {"slots": [{"start": "2026-12-07T10:00:00+05:30", "end": "2026-12-07T10:30:00+05:30"}],
                           "unknown": [], "time_zone": "UTC+05:30"},
    "calendar.create_event": {"event_id": "e1", "link": "https://calendar.google.com/e1",
                               "start": "2026-12-07T10:00:00+05:30", "end": "2026-12-07T10:30:00+05:30"},
    "slack.list_channels": [{"id": "C1", "name": "atlas-dev", "is_private": False, "is_member": True, "members": 3}],
    "slack.read_channel_history": [{"author": "Alex", "text": "Ready", "time": NOW,
                                     "permalink": "https://example.slack.com/archives/C1/p1", "replies": 0}],
    "slack.post_message": {"ts": "1764760000.000300", "channel": "#atlas-dev",
                            "permalink": "https://example.slack.com/archives/C1/p1764760000000300"},
    "github.list_issues": [{"number": 7, "title": "Pricing", "state": "open", "author": "sam", "labels": ["design"],
                             "url": "https://github.com/x/7", "updated_at": NOW}],
    "github.list_pull_requests": [{"number": 8, "title": "Export", "state": "open", "author": "alex", "draft": True,
                                    "url": "https://github.com/x/8", "updated_at": NOW}],
    "github.create_issue": {"number": 9, "url": "https://github.com/x/9"},
    "discord.read_channel": [{"author": "sam", "content": "Ready", "time": NOW}],
    "discord.post_message": {"message_id": "m1", "channel": "#atlas-dev"},
    "memory.search": [{"item_id": "mem1", "type": "project", "content": "Atlas launches soon", "source": None,
                        "updated_at": NOW}],
    "memory.save": {"item_id": "mem1", "type": "project", "content": "Atlas launches soon"},
}


def assert_valid(tool: str, result: ToolResult) -> None:
    spec = default_catalog().get(tool)
    assert spec is not None
    assert validate_tool_result(tool, spec.result_model, result) == result.output


def test_every_production_tool_requires_and_exposes_a_typed_result_schema() -> None:
    specs = list(default_catalog())
    assert len(specs) == 22
    for spec in specs:
        assert isinstance(spec.result_model, type) and issubclass(spec.result_model, BaseModel)
        assert spec.to_public()["result_schema"] == spec.result_model.model_json_schema()


def test_a_future_tool_cannot_omit_or_use_a_non_pydantic_schema() -> None:
    with pytest.raises(TypeError):
        ToolSpec("future.tool", "file_data", "files", RiskTier.READ, "Future", FilesSearchArgs)  # type: ignore[call-arg]
    spec = ToolSpec("future.tool", "file_data", "files", RiskTier.READ, "Future", FilesSearchArgs, dict)
    with pytest.raises(ValueError, match="result_model"):
        Catalog({spec.name: spec})


@pytest.mark.parametrize("tool", sorted(REPRESENTATIVE_OUTPUTS))
def test_representative_result_is_valid_without_changing_json_shape(tool: str) -> None:
    spec = default_catalog().get(tool)
    output = deepcopy(REPRESENTATIVE_OUTPUTS[tool])
    assert spec is not None
    assert validate_tool_result(tool, spec.result_model, ToolResult(output, "Representative result")) == output


@pytest.mark.parametrize("tool,output", [
    ("files.search", None),
    ("files.search", ""),
    ("files.read", {}),
    ("web.fetch", {"url": "https://example.com", "text": "", "truncated": False}),
    ("discord.read_channel", [{"author": "sam", "content": "Ready"}]),
    ("calendar.freebusy", {"slots": [{"start": NOW, "end": NOW}], "unknown": [], "time_zone": "UTC"}),
    ("github.list_issues", [{**REPRESENTATIVE_OUTPUTS["github.list_issues"][0], "labels": ["design", 7]}]),
])
def test_empty_missing_wrong_type_and_nested_results_are_malformed(tool: str, output: Any) -> None:
    spec = default_catalog().get(tool)
    assert spec is not None
    with pytest.raises(ToolResultInvalid):
        validate_tool_result(tool, spec.result_model, ToolResult(output, "Malformed"))


def test_envelope_and_verified_identifier_validation() -> None:
    spec = default_catalog().get("discord.post_message")
    assert spec is not None
    with pytest.raises(ToolResultInvalid, match="ToolResult envelope"):
        validate_tool_result("discord.post_message", spec.result_model, {"message_id": "m1"})
    with pytest.raises(ToolResultInvalid, match="summary"):
        validate_tool_result("discord.post_message", spec.result_model,
                             ToolResult({"message_id": "m1", "channel": "#atlas-dev"}, ""))
    with pytest.raises(ToolResultInvalid, match="required for a verified result"):
        validate_tool_result("discord.post_message", spec.result_model,
                             ToolResult({"message_id": "", "channel": "#atlas-dev"}, "Posted"))


def test_malformed_result_is_persistent_validation_never_retried_or_propagated() -> None:
    secret = "SECRET-MALFORMED-PAYLOAD"
    bad = [{"path": f"D:\\{secret}.md", "name": 7, "size": 10, "modified": NOW}]
    attempts: list[int] = []

    def malformed(args: Any, context: Any) -> ToolResult:
        attempts.append(1)
        return ToolResult(bad, "Pretend this succeeded")

    world = World([
        s("S1", "file_data", "files.search", {"query": "notes"}),
        s("S2", "file_data", "files.read", {"path": "{{S1.output.0.path}}"}, ["S1"]),
    ], handlers={"files.search": malformed})

    world.start()

    first, second = world.step("S1"), world.step("S2")
    assert first.status == "failed" and first.error is not None
    assert first.error["class"] == "validation" and first.error["result_validation"] == "malformed"
    assert first.output is None and second.status == "skipped" and second.output is None
    assert len(attempts) == 1 and first.attempts == 1
    call = world.db.query_one("SELECT status, error_json FROM tool_calls WHERE run_id = ?", (world.run_id,))
    assert call["status"] == "malformed"
    persisted_error = json.loads(call["error_json"])
    assert persisted_error["result_validation"] == "malformed" and persisted_error["details"]
    finished = next(event for event in world.audit.list(run_id=world.run_id)
                    if event.event_type == "step.finished" and event.payload["step"] == "S1")
    assert finished.payload["error"]["result_validation"] == "malformed"
    safe_text = json.dumps([first.error, persisted_error, finished.payload])
    assert secret not in safe_text and "Pretend this succeeded" not in safe_text
    report = world.run().final_report
    assert world.run().status.value == "FAILED"
    assert report["status"] == "FAILED" and report["results"] == []
    assert report["counts"] == {"failed": 1, "skipped": 1}
    assert report["headline"].startswith("0 of 2 steps finished")


def test_normal_tool_error_is_not_mislabeled_as_malformed() -> None:
    def missing(args: Any, context: Any) -> ToolResult:
        raise ToolError("not_found", "The folder does not exist.")

    world = World([s("S1", "file_data", "files.search", {"query": "notes"})], handlers={"files.search": missing})
    world.start()

    assert world.step("S1").error["class"] == "not_found"
    assert "result_validation" not in world.step("S1").error
    assert world.db.query_one("SELECT status FROM tool_calls WHERE run_id = ?", (world.run_id,))["status"] == "failed"


def test_valid_unverified_action_keeps_verification_failure_after_approval() -> None:
    def unverified(args: Any, context: Any) -> ToolResult:
        return ToolResult({"ts": "", "channel": "#atlas-dev", "permalink": ""}, "Not confirmed",
                          verified=False, verification="Message not found.")

    world = World([s("S1", "communication", "slack.post_message", {"channel": "atlas-dev", "text": "Agenda"})],
                  handlers={"slack.post_message": unverified})
    world.start()
    approval = world.pending_approval()
    world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)

    assert world.step("S1").error["class"] == "verification_failed"
    assert world.db.query_one("SELECT status FROM tool_calls WHERE run_id = ?", (world.run_id,))["status"] == "unverified"


def test_malformed_action_after_approval_cannot_claim_success() -> None:
    def malformed(args: Any, context: Any) -> ToolResult:
        return ToolResult({"message_id": 99, "channel": "#atlas-dev"}, "Pretend posted")

    world = World(POST_PLAN, handlers={"discord.post_message": malformed})
    world.start()
    approval = world.pending_approval()
    world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)

    assert world.step("S2").status == "failed" and world.step("S2").error["class"] == "validation"
    assert world.run().status.value == "PARTIALLY_SUCCEEDED"
    action = world.run().final_report["actions"][0]
    assert action["status"] == "failed" and world.db.query_one(
        "SELECT status FROM tool_calls WHERE step_key = 'S2'")["status"] == "malformed"


def test_file_connector_results_validate(tmp_path: Path) -> None:
    root = tmp_path / "notes"
    root.mkdir()
    source = root / "atlas.md"
    source.write_text("Atlas pricing", encoding="utf-8")
    scope = FileScope(mode="selected_folders", folders=(str(root),))

    def trash(path: str) -> None:
        Path(path).unlink()

    tools = FileTools(lambda: scope, trash=trash, search_index=None)
    assert_valid("files.search", tools.search(FilesSearchArgs(query="Atlas", include_text=True), CTX))
    assert_valid("files.read", tools.read(FilesPathArgs(path=str(source)), CTX))
    destination = root / "archive.md"
    assert_valid("files.move", tools.move(FilesMoveArgs(source=str(source), destination=str(destination)), CTX))
    assert_valid("files.delete", tools.delete(FilesPathArgs(path=str(destination)), CTX))


def test_web_connector_results_validate() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/search":
            return httpx.Response(200, json={"results": [{"title": "Atlas", "url": "https://example.com/a",
                                                           "content": "News"}]})
        return httpx.Response(200, json={"results": [{"url": "https://example.com/a", "raw_content": "Body"}],
                                          "failed_results": []})

    tools = WebTools(TavilyClient(lambda: "synthetic-key", transport=httpx.MockTransport(answer)))
    assert_valid("web.search", tools.search(WebSearchArgs(query="Atlas"), CTX))
    assert_valid("web.fetch", tools.fetch(WebFetchArgs(url="https://example.com/a"), CTX))


def test_google_connector_results_validate() -> None:
    gmail = GmailTools(api(FakeGoogle()))
    assert_valid("gmail.search", gmail.search(GmailSearchArgs(query="Atlas"), CTX))
    assert_valid("gmail.read", gmail.read(GmailReadArgs(message_id="m1"), CTX))
    assert_valid("gmail.draft", gmail.draft(compose(), CTX))
    assert_valid("gmail.send", gmail.send(compose(), CTX))
    calendar = CalendarTools(api(FakeGoogle()), zone=lambda: IST)
    freebusy = calendar.freebusy(CalendarFreeBusyArgs(attendees=["alex@example.com"], time_min=MONDAY,
                                                       time_max=MONDAY + timedelta(hours=3),
                                                       duration_minutes=30), CTX)
    assert_valid("calendar.freebusy", freebusy)
    created = calendar.create_event(CalendarCreateEventArgs(
        title="Atlas", start=MONDAY + timedelta(hours=1),
        end=MONDAY + timedelta(hours=1, minutes=30)), CTX)
    assert_valid("calendar.create_event", created)


def test_slack_connector_results_validate() -> None:
    tools = slack_tools(FakeSlack())
    assert_valid("slack.list_channels", tools.list_channels(SlackListChannelsArgs(), CTX))
    assert_valid("slack.read_channel_history", tools.read_channel_history(SlackReadArgs(channel="#atlas-dev"), CTX))
    assert_valid("slack.post_message", tools.post_message(SlackPostArgs(channel="#atlas-dev", text="Agenda"), CTX))


def test_discord_connector_results_validate() -> None:
    tools = discord_tools(FakeDiscord())
    assert_valid("discord.read_channel", tools.read_channel(DiscordReadArgs(channel="#atlas-dev"), CTX))
    assert_valid("discord.post_message", tools.post_message(DiscordPostArgs(channel="#atlas-dev", content="Agenda"), CTX))


def test_github_connector_results_validate() -> None:
    tools = github_tools(FakeGitHub())
    assert_valid("github.list_issues", tools.list_issues(GitHubRepoListArgs(repo=REPO), CTX))
    assert_valid("github.list_pull_requests", tools.list_pull_requests(GitHubRepoListArgs(repo=REPO), CTX))
    assert_valid("github.create_issue", tools.create_issue(GitHubCreateIssueArgs(repo=REPO, title="Atlas"), CTX))


def test_memory_connector_results_validate() -> None:
    tools, maya, *_ = memory_setup()
    assert isinstance(tools, MemoryTools)
    saved = tools.save(MemorySaveArgs(type="project", content="Atlas launches soon"), maya)
    assert_valid("memory.save", saved)
    assert_valid("memory.search", tools.search(MemorySearchArgs(query="Atlas launches"), maya))
