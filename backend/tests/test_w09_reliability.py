"""W09: functional reliability measured through the real execution engine with injected failures.

Every failure kind (rate limit, timeout, revoked credentials, malformed output, verifier mismatch, crash) must end in
an honest non-success, never a false SUCCEEDED, and retries must stay bounded. Approval enforcement is measured over
every high-impact tool in the catalog (plus a tool raised to high impact by policy): the handler must never run before
the exact payload is approved, and never after a rejection. Fake connectors only; nothing is sent anywhere.
"""
import sys
from collections.abc import Callable
from typing import Any

import pytest

from agentos.catalog import default_catalog
from agentos.governance import Policy, RiskTier
from agentos.orchestration.states import RunStatus
from agentos.tools.base import ToolError, ToolResult
from test_executor import World, fake_tool_output, s

READ = "discord.read_channel"
READ_PLAN = [s("S1", "communication", READ, {"channel": "atlas-dev"}), s("S2", "communication", None, deps=["S1"])]
POST = "discord.post_message"
POST_ARGS = {"channel": "atlas-dev", "content": "Atlas demo"}


class Scripted:
    """A handler that fails with the given errors in order, then succeeds. Counts every real invocation."""

    def __init__(self, name: str, failures: list[Exception | str], output: Any = None) -> None:
        self.name, self.failures, self.calls = name, list(failures), 0
        self.output = fake_tool_output(name) if output is None else output

    def __call__(self, args: Any, context: Any) -> ToolResult:
        self.calls += 1
        if self.failures:
            failure = self.failures.pop(0)
            if failure == "malformed":
                return ToolResult({"unexpected": "shape"}, "Returned something odd")
            raise failure  # type: ignore[misc]
        return ToolResult(self.output, "done", verification="Read back.")


def rate_limited() -> ToolError:
    return ToolError("transient", "Discord answered HTTP 429 Too Many Requests.", transient=True)


def timed_out() -> ToolError:
    return ToolError("transient", "Discord did not answer within 20 seconds.", transient=True)


def revoked() -> ToolError:
    return ToolError("not_connected", "The Discord bot token was revoked. Reconnect Discord in Integrations.")


READ_FAILURES: dict[str, Callable[[], list[Exception | str]]] = {
    "HTTP 429 every time": lambda: [rate_limited()] * 5,
    "timeout every time": lambda: [timed_out()] * 5,
    "revoked credentials": lambda: [revoked()] * 5,
    "malformed output": lambda: ["malformed"],
    "connector crash": lambda: [RuntimeError("socket closed unexpectedly")],
}


def run_read(failures: list[Exception | str]) -> tuple[World, Scripted]:
    handler = Scripted(READ, failures)
    world = World(READ_PLAN, handlers={READ: handler})
    world.start()
    return world, handler


@pytest.mark.parametrize("kind", sorted(READ_FAILURES))
def test_an_injected_read_failure_never_ends_in_a_false_success(kind: str) -> None:
    world, handler = run_read(READ_FAILURES[kind]())

    assert world.run().status is not RunStatus.SUCCEEDED
    assert world.step("S1").status != "succeeded"
    assert world.step("S1").error is not None and world.step("S1").error["message"]
    assert world.step("S2").status != "succeeded"  # nothing downstream pretends the data arrived
    assert handler.calls <= 3  # one call plus at most two bounded retries


def test_a_rate_limit_that_clears_is_retried_and_succeeds() -> None:
    world, handler = run_read([rate_limited()])

    assert world.run().status is RunStatus.SUCCEEDED
    assert handler.calls == 2


def test_malformed_output_is_not_retried_as_if_it_were_transient() -> None:
    world, handler = run_read(["malformed"])

    assert handler.calls == 1
    assert world.step("S1").error["class"] in ("malformed", "validation", "failed")


# ---- actions: verifier mismatch, lost response, and approval enforcement ------------------------------------------

def approve(world: World) -> None:
    approval = world.pending_approval()
    world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)


@pytest.mark.parametrize("failure", [
    ToolError("verification_failed", "Posted, but the message was not found when read back.", maybe_sent=True),
    ToolError("transient", "Discord did not answer after the post was sent.", transient=True, maybe_sent=True),
], ids=["verifier mismatch", "lost response"])
def test_an_action_whose_result_cannot_be_confirmed_is_never_reported_as_done(failure: ToolError) -> None:
    handler = Scripted(POST, [failure] * 3)
    world = World([s("S1", "communication", POST, POST_ARGS)], handlers={POST: handler})
    world.start()
    approve(world)

    assert world.run().status is not RunStatus.SUCCEEDED
    assert world.step("S1").status != "succeeded"
    assert handler.calls == 1  # an action that may have happened is never repeated automatically


HIGH_IMPACT_ARGS: dict[str, dict[str, Any]] = {
    "files.delete": {"path": "D:\\Atlas\\old-draft.txt"},
    "gmail.send": {"to": ["alex@example.com"], "subject": "Atlas demo", "body": "Ready"},
    "calendar.create_event": {"title": "Atlas demo", "start": "2027-01-11T10:00:00+05:30",
                              "end": "2027-01-11T10:30:00+05:30", "attendees": ["sam@example.com"]},
    "slack.post_message": {"channel": "atlas-dev", "text": "Atlas demo"},
    "github.create_issue": {"repo": "example/atlas", "title": "Atlas demo", "body": "Ready"},
    "discord.post_message": POST_ARGS,
}


def gated_world(tool: str, args: dict[str, Any], policy: Policy | None = None) -> tuple[World, list[str]]:
    spec = default_catalog().get(tool)
    assert spec is not None
    calls: list[str] = []
    world = World([s("S1", spec.agent, tool, args)], policy=policy)

    def handler(call_args: Any, context: Any) -> ToolResult:
        calls.append(tool)
        raise ToolError("failed", "The fake connector stops here; the test only measures the gate.")

    world.registry.register(tool, handler)
    return world, calls


def test_every_high_impact_tool_in_the_catalog_is_covered_by_this_measurement() -> None:
    high_impact = {spec.name for spec in default_catalog() if spec.risk is RiskTier.HIGH_IMPACT}

    assert high_impact == set(HIGH_IMPACT_ARGS)


@pytest.mark.parametrize("tool", sorted(HIGH_IMPACT_ARGS))
def test_a_high_impact_action_never_runs_before_its_exact_payload_is_approved(tool: str) -> None:
    world, calls = gated_world(tool, HIGH_IMPACT_ARGS[tool])

    world.start()

    assert calls == []
    assert world.run().status is RunStatus.WAITING_FOR_APPROVAL
    approval = world.pending_approval()
    assert approval.payload["tool"] == tool
    for key, value in HIGH_IMPACT_ARGS[tool].items():
        assert approval.payload["args"][key] == value


@pytest.mark.parametrize("tool", sorted(HIGH_IMPACT_ARGS))
def test_a_rejected_high_impact_action_never_runs(tool: str) -> None:
    world, calls = gated_world(tool, HIGH_IMPACT_ARGS[tool])
    world.start()
    approval = world.pending_approval()

    world.engine.decide(world.owner, approval.approval_id, "reject", approval.payload_hash, reason="Not now")

    assert calls == []
    assert world.run().status is not RunStatus.SUCCEEDED


def test_approval_without_the_native_confirmation_is_refused_and_nothing_runs() -> None:
    world, calls = gated_world(POST, POST_ARGS)
    world.start()
    approval = world.pending_approval()

    with pytest.raises(Exception):  # noqa: B017 - the engine's own approval error type
        world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=False)

    assert calls == []


def test_a_tool_raised_to_high_impact_by_policy_is_gated_too() -> None:
    policy = Policy.default().with_override("files.move", RiskTier.HIGH_IMPACT)
    world, calls = gated_world("files.move", {"source": "D:\\Atlas\\a.txt", "destination": "D:\\Atlas\\b.txt"},
                               policy)

    world.start()

    assert calls == []
    assert world.pending_approval().payload["tool"] == "files.move"


# ---- benchmark root causes: a folder named in words, and over-planning -------------------------------------------

def atlas_files(tmp_path: Any) -> Any:
    from agentos.tools.files import FileScope, FileTools
    notes = tmp_path / "project-atlas" / "Q3 notes"
    notes.mkdir(parents=True)
    (notes / "risks.md").write_text("Atlas risks: launch slips", encoding="utf-8")
    (tmp_path / "project-atlas" / "team.md").write_text("Atlas team: Sam is design lead", encoding="utf-8")
    scope = FileScope(mode="selected_folders", folders=(str(tmp_path / "project-atlas"),))
    return FileTools(lambda: scope, search_index=None)


def search(tools: Any, query: str, folder: str | None) -> Any:
    from agentos.catalog import FilesSearchArgs
    from agentos.tools.base import ToolContext
    return tools.search(FilesSearchArgs(query=query, folder=folder), ToolContext("r" * 32, "S1", "p"))


@pytest.mark.parametrize("folder", ["Atlas notes", "my Atlas files", "Q3 notes", "q3  NOTES", "project-atlas"])
def test_a_folder_named_in_words_searches_inside_the_scope_instead_of_failing(tmp_path: Any, folder: str) -> None:
    result = search(atlas_files(tmp_path), "risks.md", folder)

    assert [hit["name"] for hit in result.output] == ["risks.md"]


def test_a_folder_path_outside_the_scope_is_still_refused(tmp_path: Any) -> None:
    outside = tmp_path / "elsewhere"
    outside.mkdir()

    with pytest.raises(ToolError) as refused:
        search(atlas_files(tmp_path), "risks.md", str(outside))

    assert refused.value.error_class == "forbidden"


def test_the_planner_is_told_to_use_the_fewest_tools_and_full_folder_paths() -> None:
    from agentos.llm.generator import SYSTEM_PROMPT

    assert "fewest tools" in SYSTEM_PROMPT
    assert "without listing channels" in SYSTEM_PROMPT and "without checking free/busy" in SYSTEM_PROMPT
    path_form = "a full Windows path" if sys.platform == "win32" else "a full absolute path such as /home/you/Documents"
    assert f'files.search "folder" must be {path_form}' in SYSTEM_PROMPT


def test_the_model_check_reports_no_models_instead_of_crashing_on_a_null_list() -> None:
    import httpx

    from agentos.llmcheck import list_models

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": None, "object": "list", "success": True})

    assert list_models("https://llm.example.test/v1", "fake-key", transport=httpx.MockTransport(answer)) == []
