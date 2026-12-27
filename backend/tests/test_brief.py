"""Morning brief: off until turned on, once a day after the chosen time, and its plan only runs by itself when every
step is read-only. In-memory database, fixed clock, synthetic plans; tools are not connected, so nothing external
is called."""
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentos.app import PROFILE_HEADER, TOKEN_HEADER, Settings, create_app
from agentos.brief import AUTO_RAN, BRIEF_GOAL, FAILED, NEEDS_REVIEW, BriefRunner, load_brief, save_brief_settings
from agentos.db import Database
from agentos.orchestration.plan import PlanDraft, PlanStepDraft
from agentos.orchestration.planner import LlmUnavailable
from agentos.services import AppServices
from agentos.tools.base import ConnectorState, ToolRegistry, ToolResult

TOKEN = "t" * 64
IST = timezone(timedelta(hours=5, minutes=30))
READ_STEP = PlanStepDraft(key="S1", title="Read #atlas-dev", agent="communication", tool="discord.read_channel",
                          args={"channel": "atlas-dev"}, depends_on=[], expected_outcome="Messages listed")
POST_STEP = PlanStepDraft(key="S2", title="Post a summary", agent="communication", tool="discord.post_message",
                          args={"channel": "atlas-dev", "content": "Summary"}, depends_on=[], expected_outcome="Posted")
UNCONNECTED_STEP = PlanStepDraft(key="S1", title="Unread mail", agent="communication", tool="gmail.search",
                                 args={"query": "is:unread"}, depends_on=[], expected_outcome="Unread mail listed")
MESSAGES = [{"author": "sam", "content": "Pricing page is ready", "time": "2026-12-27T03:00:00+00:00"}]


class Generator:
    def __init__(self) -> None:
        self.steps = [READ_STEP]
        self.fail = False

    def generate(self, request: Any) -> PlanDraft:
        if self.fail:
            raise LlmUnavailable("No AI model is set up.")
        return PlanDraft(summary="Brief", steps=list(self.steps))


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 27, 9, 0, tzinfo=IST)

    def __call__(self) -> datetime:
        return self.now


class App:
    def __init__(self) -> None:
        self.generator = Generator()
        self.db = Database.in_memory()
        self.posted: list[Any] = []
        registry = ToolRegistry()
        registry.register("discord.read_channel", lambda args, ctx: ToolResult(MESSAGES, "Read 1 message"))
        registry.register("discord.post_message", lambda args, ctx: self.posted.append(args))
        registry.register_connector("discord", lambda: ConnectorState("discord", True, "test bot"))
        services = AppServices.create(self.db, generator_factory=lambda: self.generator,
                                      llm_status=lambda: {"configured": True}, registry=registry, synchronous=True)
        self.client = TestClient(create_app(Settings(token=TOKEN, port=0), services))
        self.clock = Clock()
        self.runner: BriefRunner = self.client.app.state.brief
        self.runner.clock = self.clock
        self.admin = self._profile("Arjun", "admin")
        self.member = self._profile("Maya", "member")

    def _profile(self, name: str, role: str) -> str:
        acting = getattr(self, "admin", None)
        response = self.client.post("/api/profiles", json={"display_name": name, "role": role},
                                    headers={TOKEN_HEADER: TOKEN, **({PROFILE_HEADER: acting} if acting else {})})
        return response.json()["data"]["profile_id"]

    def headers(self, profile_id: str) -> dict[str, str]:
        return {TOKEN_HEADER: TOKEN, PROFILE_HEADER: profile_id}

    def run_status(self, run_id: str) -> str:
        return self.db.query_one("SELECT status FROM runs WHERE run_id = ?", (run_id,))["status"]


@pytest.fixture()
def app() -> App:
    return App()


def test_the_brief_is_off_until_turned_on(app: App) -> None:
    assert load_brief(app.db, app.member)["enabled"] is False
    assert app.runner.tick() == 0
    assert app.db.query_one("SELECT COUNT(*) AS n FROM runs")["n"] == 0


def test_a_read_only_brief_runs_by_itself_once_a_day_after_its_time(app: App) -> None:
    save_brief_settings(app.db, app.member, True, "08:30")

    assert app.runner.tick() == 1
    assert app.runner.tick() == 0  # same day: not again

    last = load_brief(app.db, app.member)["last"]
    assert last["outcome"] == AUTO_RAN and last["trigger"] == "schedule" and last["date"] == "2026-12-27"
    assert app.run_status(last["run_id"]) == "SUCCEEDED"  # it was started by itself and finished
    thread = app.client.get(f"/api/threads/{last['thread_id']}", headers=app.headers(app.member)).json()["data"]
    assert thread["thread"]["title"].startswith("Morning brief")
    assert thread["turns"][0]["content"] == BRIEF_GOAL and thread["turns"][0]["run_id"] == last["run_id"]

    app.clock.now += timedelta(days=1)
    assert app.runner.tick() == 1


def test_it_waits_for_the_chosen_time(app: App) -> None:
    save_brief_settings(app.db, app.member, True, "10:15")

    assert app.runner.tick() == 0
    app.clock.now = app.clock.now.replace(hour=10, minute=15)
    assert app.runner.tick() == 1


def test_a_plan_with_a_step_that_is_not_read_only_never_runs_by_itself(app: App) -> None:
    app.generator.steps = [READ_STEP, POST_STEP]
    save_brief_settings(app.db, app.member, True, "08:00")

    app.runner.tick()

    last = load_brief(app.db, app.member)["last"]
    assert last["outcome"] == NEEDS_REVIEW and "does more than read" in last["note"]
    assert app.run_status(last["run_id"]) == "PLAN_READY"
    assert app.db.query_one("SELECT COUNT(*) AS n FROM tool_calls")["n"] == 0 and app.posted == []


def test_a_plan_using_an_app_that_is_not_connected_is_left_to_review(app: App) -> None:
    app.generator.steps = [UNCONNECTED_STEP]
    save_brief_settings(app.db, app.member, True, "08:00")

    app.runner.tick()

    last = load_brief(app.db, app.member)["last"]
    assert last["outcome"] == NEEDS_REVIEW and "Connect" in last["note"]
    assert app.run_status(last["run_id"]) == "PLAN_READY"


def test_a_brief_that_cannot_be_planned_is_reported_once(app: App) -> None:
    app.generator.fail = True
    save_brief_settings(app.db, app.member, True, "08:00")

    assert app.runner.tick() == 1
    assert app.runner.tick() == 0

    last = load_brief(app.db, app.member)["last"]
    assert last["outcome"] == FAILED and last["note"]


def test_each_profile_has_its_own_brief(app: App) -> None:
    save_brief_settings(app.db, app.member, True, "08:00")

    app.runner.tick()

    assert load_brief(app.db, app.admin)["last"] is None
    assert app.db.query_one("SELECT COUNT(*) AS n FROM runs WHERE profile_id = ?", (app.admin,))["n"] == 0


def test_routes_change_settings_run_now_and_audit(app: App) -> None:
    headers = app.headers(app.member)

    saved = app.client.put("/api/brief", json={"enabled": True, "time": "07:45"}, headers=headers).json()
    bad = app.client.put("/api/brief", json={"enabled": True, "time": "7:45pm"}, headers=headers)
    ran = app.client.post("/api/brief/run", headers=headers)

    assert saved["ok"] and saved["data"]["time"] == "07:45"
    assert bad.status_code == 422
    assert ran.status_code == 201 and ran.json()["data"]["trigger"] == "manual"
    assert app.client.get("/api/brief", headers=headers).json()["data"]["last"]["outcome"] == AUTO_RAN
    events = {r["event_type"] for r in app.db.query("SELECT event_type FROM audit_events")}
    assert {"brief.settings_changed", "brief.prepared"} <= events


def test_deleting_a_profile_removes_its_brief(app: App) -> None:
    from agentos.privacy import delete_profile

    save_brief_settings(app.db, app.member, True, "08:00")
    delete_profile(app.db, app.member)

    assert app.db.query_one("SELECT 1 FROM settings WHERE key = ?", (f"brief:{app.member}",)) is None
