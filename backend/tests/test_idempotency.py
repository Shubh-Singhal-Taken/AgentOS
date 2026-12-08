"""W05-B: idempotent side effects and safe recovery. Fake connectors and transports only; nothing real is sent."""
import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

import agentos.db as db_module
from agentos.catalog import CalendarCreateEventArgs, DiscordPostArgs, FilesMoveArgs, FilesPathArgs, GmailComposeArgs
from agentos.db import Database
from agentos.governance import Role
from agentos.migrations import MIGRATIONS
from agentos.orchestration.approvals import ApprovalError
from agentos.orchestration.idempotency import action_key
from agentos.tools.base import ToolContext, ToolError, ToolResult
from agentos.tools.discord import DiscordClient, DiscordTools
from agentos.tools.files import FileScope, FileTools
from agentos.tools.google import CalendarTools, GmailTools, GoogleApi
from test_executor import POST_PLAN, World

POSTED = {"message_id": "m1", "channel": "#atlas-dev"}


class FlakyPost:
    """A Discord post whose answer can be lost; records every real invocation."""

    def __init__(self, failures: list[ToolError]) -> None:
        self.failures = failures
        self.keys: list[str | None] = []

    def __call__(self, args: Any, ctx: ToolContext) -> ToolResult:
        self.keys.append(ctx.idempotency_key)
        if self.failures:
            raise self.failures.pop(0)
        return ToolResult(POSTED, "Posted", verification="Read back.")


def lost() -> ToolError:
    return ToolError("transient", "Discord did not answer in time.", transient=True)


def approve(world: World) -> Any:
    approval = world.pending_approval()
    world.engine.decide(world.owner, approval.approval_id, "approve", approval.payload_hash, confirmed=True)
    return approval


def statuses(world: World) -> list[str]:
    return [a["status"] for a in world.engine.action_attempts(world.run_id)]


def test_a_lost_response_is_recorded_as_uncertain_never_as_failed_or_succeeded() -> None:
    post = FlakyPost([lost()])
    world = World(POST_PLAN, handlers={"discord.post_message": post})
    world.start()

    approval = approve(world)

    step = world.step("S2")
    assert step.status == "failed" and step.error["class"] == "verification_failed"
    assert statuses(world) == ["uncertain"]
    assert post.keys == [action_key(world.run_id, "S2", approval.payload_hash)]
    assert world.run().status.value != "SUCCEEDED"  # no false success


def test_retry_after_a_lost_response_recovers_the_effect_without_posting_again() -> None:
    post = FlakyPost([lost()])
    world = World(POST_PLAN, handlers={"discord.post_message": post})
    world.registry.register_recovery("discord.post_message",
                                     lambda args, ctx: ToolResult(POSTED, "found", verification="Found the earlier post."))
    world.start()
    first = approve(world)

    world.engine.retry_step(world.owner, world.run_id, "S2")
    assert world.approvals.get(first.approval_id).status == "invalidated"  # the old approval can never authorize it
    fresh = approve(world)

    assert fresh.approval_id != first.approval_id and fresh.payload_hash == first.payload_hash
    assert world.step("S2").status == "succeeded" and len(post.keys) == 1
    assert statuses(world) == ["recovered"]
    assert "action.recovered" in [e.event_type for e in world.audit.list(run_id=world.run_id)]


def test_an_unconfirmable_earlier_attempt_is_never_repeated() -> None:
    post = FlakyPost([lost()])
    world = World(POST_PLAN, handlers={"discord.post_message": post})
    world.registry.register_recovery("discord.post_message", lambda args, ctx: None)  # not found either way
    world.start()
    approve(world)

    world.engine.retry_step(world.owner, world.run_id, "S2")
    approve(world)

    step = world.step("S2")
    assert step.status == "failed" and "not repeated" in step.error["message"]
    assert len(post.keys) == 1 and statuses(world) == ["uncertain"]


def test_a_definite_failure_can_be_retried_through_a_fresh_approval() -> None:
    refused = ToolError("transient", "Discord is busy (HTTP 429).", transient=True, maybe_sent=False)
    post = FlakyPost([refused])
    world = World(POST_PLAN, handlers={"discord.post_message": post})
    world.start()
    approve(world)
    assert world.step("S2").error["class"] == "transient"

    world.engine.retry_step(world.owner, world.run_id, "S2")
    approve(world)

    assert world.step("S2").status == "succeeded" and len(post.keys) == 2
    assert statuses(world) == ["failed", "succeeded"]


def test_a_recorded_success_is_reused_and_never_sent_twice() -> None:
    post = FlakyPost([])
    world = World(POST_PLAN, handlers={"discord.post_message": post})
    world.start()
    approve(world)
    world.db.execute("UPDATE plan_steps SET status = 'executing' WHERE run_id = ? AND step_key = 'S2'", (world.run_id,))
    world.db.execute("UPDATE runs SET status = 'RUNNING' WHERE run_id = ?", (world.run_id,))

    world.engine._execute_approved(world.run_id, "S2")  # e.g. a duplicated execution after a crash

    assert len(post.keys) == 1 and world.step("S2").status == "succeeded"
    assert "action.deduplicated" in [e.event_type for e in world.audit.list(run_id=world.run_id)]


def test_another_member_cannot_retry_an_action() -> None:
    world = World(POST_PLAN, handlers={"discord.post_message": FlakyPost([lost()])})
    world.start()
    approve(world)
    other = world.profiles.create("Daniel", Role.MEMBER)

    with pytest.raises(Exception):
        world.engine.retry_step(other, world.run_id, "S2")
    assert world.step("S2").status == "failed"


def test_an_attempt_cut_off_by_a_restart_becomes_uncertain() -> None:
    world = World(POST_PLAN)
    world.engine.ledger.begin("k" * 64, world.run_id, "S2", "discord.post_message", "h" * 64, None)

    world.engine.resume_interrupted()

    assert statuses(world) == ["uncertain"]


def test_an_expired_request_can_be_asked_again_with_the_same_payload_and_a_new_id() -> None:
    world = World(POST_PLAN)
    world.start()
    old = world.pending_approval()
    world.clock.now += timedelta(minutes=16)
    world.engine.expire_and_resume()
    assert world.step("S2").status == "expired"
    member = world.profiles.create("Daniel", Role.MEMBER)
    with pytest.raises(ApprovalError):
        world.engine.request_again(member, old.approval_id)

    fresh = world.engine.request_again(world.owner, old.approval_id)

    assert fresh.approval_id != old.approval_id and fresh.payload_hash == old.payload_hash
    assert fresh.reissued_from == old.approval_id and world.step("S2").status == "awaiting_approval"
    assert world.calls == []
    with pytest.raises(ApprovalError):
        world.engine.request_again(world.owner, old.approval_id)  # only once
    with pytest.raises(ApprovalError) as caught:
        world.engine.decide(world.owner, fresh.approval_id, "approve", fresh.payload_hash, confirmed=False)
    assert caught.value.error_class == "confirmation_required"
    world.engine.decide(world.owner, fresh.approval_id, "approve", fresh.payload_hash, confirmed=True)
    assert len(world.calls) == 1


def test_only_an_expired_request_can_be_asked_again() -> None:
    world = World(POST_PLAN)
    world.start()
    pending = world.pending_approval()

    with pytest.raises(ApprovalError) as caught:
        world.engine.request_again(world.owner, pending.approval_id)
    assert caught.value.error_class == "conflict"


def test_real_v7_database_migrates_to_v8_keeping_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "agentos-v7.sqlite3"
    with monkeypatch.context() as context:
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:7])
        legacy = Database(str(path))
        assert legacy.schema_version() == 7
        legacy.execute("INSERT INTO profiles(profile_id,display_name,role,created_at) VALUES('p1','Maya','member','t')")
        legacy.close()

    with monkeypatch.context() as context:  # exactly v7 -> v8, independent of later migrations
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:8])
        migrated = Database(str(path))

    assert migrated.schema_version() == 8
    assert migrated.query_one("SELECT display_name FROM profiles WHERE profile_id='p1'")["display_name"] == "Maya"
    columns = {r["name"] for r in migrated.query("PRAGMA table_info(approvals)")}
    assert "reissued_from" in columns
    assert migrated.query("SELECT * FROM action_attempts") == []
    migrated.close()


# ---- connector-level idempotency --------------------------------------------------------------------------------

KEY = "a" * 64
CTX = ToolContext("r" * 32, "S2", "p" * 32, idempotency_key=KEY, attempt_started_at="2026-12-07T10:00:00+00:00")


def test_discord_uses_a_nonce_so_a_resend_returns_the_same_message() -> None:
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            bodies.append(json.loads(request.content))
            return httpx.Response(200, json={"id": "9", "content": bodies[-1]["content"]})
        if request.url.path.endswith("/messages/9"):
            return httpx.Response(200, json={"id": "9", "content": bodies[-1]["content"]})
        return httpx.Response(200, json={"id": "111111111111111111", "name": "atlas-dev", "type": 0})

    tools = DiscordTools(DiscordClient(lambda: "t", transport=httpx.MockTransport(handler)))
    tools.post_message(DiscordPostArgs(channel="111111111111111111", content="Agenda"), CTX)

    assert bodies[0]["nonce"] == KEY[:25] and bodies[0]["enforce_nonce"] is True


def test_calendar_uses_a_fixed_event_id_and_reuses_an_existing_event_on_conflict() -> None:
    start = datetime(2026, 12, 8, 10, tzinfo=UTC)
    posts: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            posts.append(json.loads(request.content))
            return httpx.Response(409, json={"error": {"message": "duplicate"}})
        return httpx.Response(200, json={"id": f"agentos{KEY}", "status": "confirmed", "htmlLink": "l",
                                         "start": {"dateTime": start.isoformat()},
                                         "end": {"dateTime": (start + timedelta(minutes=30)).isoformat()}})

    calendar = CalendarTools(GoogleApi(lambda: "t", transport=httpx.MockTransport(handler)))
    args = CalendarCreateEventArgs(title="Atlas sync", start=start, end=start + timedelta(minutes=30),
                                   attendees=["alex@example.com"])

    result = calendar.create_event(args, CTX)

    assert posts[0]["id"] == f"agentos{KEY}" and len(posts) == 1
    assert result.verified and result.output["event_id"] == f"agentos{KEY}"
    assert calendar.recover_event(args, CTX).output["event_id"] == f"agentos{KEY}"


def test_gmail_marks_the_send_with_a_message_id_and_can_find_it_again() -> None:
    raws: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            raws.append(json.loads(request.content)["raw"])
            return httpx.Response(200, json={"id": "m1", "threadId": "t1"})
        if request.url.path == "/gmail/v1/users/me/messages":
            assert request.url.params["q"] == f"rfc822msgid:<{KEY}@agentos.local>"
            return httpx.Response(200, json={"messages": [{"id": "m1", "threadId": "t1"}]})
        return httpx.Response(200, json={"labelIds": ["SENT"],
                                         "payload": {"headers": [{"name": "Subject", "value": "Atlas"}]}})

    gmail = GmailTools(GoogleApi(lambda: "t", transport=httpx.MockTransport(handler)))
    args = GmailComposeArgs(to=["alex@example.com"], subject="Atlas", body="Agenda")

    gmail.send(args, CTX)
    recovered = gmail.recover_send(args, CTX)

    assert f"Message-ID: <{KEY}@agentos.local>" in base64.urlsafe_b64decode(raws[0]).decode()
    assert recovered is not None and recovered.output == {"message_id": "m1", "thread_id": "t1"}


def test_file_recovery_checks_only_what_is_on_disk(tmp_path: Path) -> None:
    source, destination = tmp_path / "a.txt", tmp_path / "b.txt"
    destination.write_text("synthetic", encoding="utf-8")
    files = FileTools(lambda: FileScope(mode="selected_folders", folders=(str(tmp_path),)), search_index=None)

    moved = files.recover_move(FilesMoveArgs(source=str(source), destination=str(destination)), CTX)
    still_here = files.recover_delete(FilesPathArgs(path=str(destination)), CTX)

    assert moved is not None and moved.output["to"] == str(destination.resolve())
    assert still_here is None
