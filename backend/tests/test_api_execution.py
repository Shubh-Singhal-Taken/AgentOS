"""HTTP API for execution: start, approvals (with the main-process confirmation header), cancel and connectors.
Fake Discord tools record calls; nothing real is sent."""
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentos.api import CONFIRM_HEADER
from agentos.app import PROFILE_HEADER, TOKEN_HEADER, Settings, create_app
from agentos.db import Database
from agentos.orchestration.plan import PlanDraft, PlanStepDraft
from agentos.orchestration.planner import PlanRequest
from agentos.services import AppServices
from agentos.tools.base import ConnectorState, ToolRegistry, ToolResult

TOKEN = "t" * 64
MESSAGES = [{"author": "sam", "content": "Pricing page is ready for review",
             "time": "2026-12-06T10:00:00+00:00"}]


class StaticGenerator:
    def generate(self, request: PlanRequest) -> PlanDraft:
        return PlanDraft(summary="Brief", steps=[
            PlanStepDraft(key="S1", title="Read #atlas-dev", agent="communication", tool="discord.read_channel",
                          args={"channel": "atlas-dev"}, expected_outcome="Messages"),
            PlanStepDraft(key="S2", title="Post summary", agent="communication", tool="discord.post_message",
                          args={"channel": "atlas-dev", "content": "Latest: {{S1.output.0.content}}"},
                          depends_on=["S1"], expected_outcome="Posted"),
        ])


class App:
    def __init__(self, discord_ready: bool = True) -> None:
        self.posted: list[dict[str, Any]] = []
        registry = ToolRegistry()
        registry.register("discord.read_channel", lambda args, ctx: ToolResult(MESSAGES, "Read 1 message"))
        registry.register("discord.post_message", self._post)
        registry.register_connector("discord", lambda: ConnectorState("discord", discord_ready, "test bot"))
        services = AppServices.create(Database.in_memory(), generator_factory=StaticGenerator,
                                      llm_status=lambda: {"configured": True}, registry=registry, synchronous=True)
        self.client = TestClient(create_app(Settings(token=TOKEN, port=0), services))
        self.admin = self.profile("Arjun", "admin")

    def _post(self, args: Any, ctx: Any) -> ToolResult:
        self.posted.append(args.model_dump())
        return ToolResult({"message_id": "m1", "channel": "#atlas-dev"}, "Posted",
                          verification="Message found in #atlas-dev")

    def headers(self, profile_id: str | None = None, **extra: str) -> dict[str, str]:
        result = {TOKEN_HEADER: TOKEN, PROFILE_HEADER: profile_id or self.admin}
        result.update(extra)
        return result

    def profile(self, name: str, role: str) -> str:
        acting = getattr(self, "admin", None)
        response = self.client.post("/api/profiles", json={"display_name": name, "role": role},
                                    headers={TOKEN_HEADER: TOKEN, **({PROFILE_HEADER: acting} if acting else {})})
        assert response.status_code == 201, response.text
        return response.json()["data"]["profile_id"]

    def planned_run(self, profile_id: str | None = None) -> dict:
        response = self.client.post("/api/runs", json={"goal_text": "Post the latest #atlas-dev news"},
                                    headers=self.headers(profile_id))
        assert response.status_code == 201, response.text
        return response.json()["data"]

    def started_run(self) -> tuple[dict, dict]:
        run = self.planned_run()
        started = self.client.post(f"/api/runs/{run['run_id']}/start", headers=self.headers())
        assert started.status_code == 200, started.text
        approvals = self.client.get("/api/approvals", params={"status": "pending"}, headers=self.headers())
        return started.json()["data"], approvals.json()["data"][0]

    def decide(self, approval: dict, decision: str, *, confirm: str | None = None, **body: Any):
        extra = {CONFIRM_HEADER: confirm} if confirm is not None else {}
        return self.client.post(f"/api/approvals/{approval['approval_id']}/decision",
                                json={"decision": decision, "payload_hash": approval["payload_hash"], **body},
                                headers=self.headers(**extra))


@pytest.fixture()
def app() -> App:
    return App()


def test_starting_a_run_stops_at_the_approval_with_the_filled_payload(app: App) -> None:
    run, approval = app.started_run()

    assert run["status"] == "WAITING_FOR_APPROVAL"
    assert approval["payload"]["args"] == {"channel": "atlas-dev", "content": "Latest: Pricing page is ready for review"}
    assert approval["goal_text"] == "Post the latest #atlas-dev news"
    assert app.posted == []


def test_approve_without_the_confirmation_header_is_refused(app: App) -> None:
    _, approval = app.started_run()

    response = app.decide(approval, "approve")

    assert response.status_code == 428
    assert response.json()["error"]["class"] == "confirmation_required"
    assert app.posted == []


def test_confirmation_for_a_different_payload_is_refused(app: App) -> None:
    _, approval = app.started_run()

    response = app.decide(approval, "approve", confirm="f" * 64)

    assert response.status_code == 428
    assert app.posted == []


def test_confirmed_approval_runs_the_action_and_finishes_the_run(app: App) -> None:
    run, approval = app.started_run()

    response = app.decide(approval, "approve", confirm=approval["payload_hash"])

    assert response.status_code == 200, response.text
    assert app.posted == [{"channel": "atlas-dev", "content": "Latest: Pricing page is ready for review"}]
    final = app.client.get(f"/api/runs/{run['run_id']}", headers=app.headers()).json()["data"]
    assert final["status"] == "SUCCEEDED"
    assert final["final_report"]["actions"][0]["verification"] == "Message found in #atlas-dev"


def test_reject_with_reason(app: App) -> None:
    run, approval = app.started_run()

    response = app.decide(approval, "reject", reason="Wrong channel")

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "rejected"
    final = app.client.get(f"/api/runs/{run['run_id']}", headers=app.headers()).json()["data"]
    assert final["status"] == "PARTIALLY_SUCCEEDED"
    assert app.posted == []


def test_edit_returns_a_new_request(app: App) -> None:
    _, approval = app.started_run()

    response = app.decide(approval, "edit", args={"channel": "atlas-dev", "content": "Edited"})

    data = response.json()["data"]
    assert response.status_code == 200 and data["status"] == "pending" and data["edited_from"] == approval["approval_id"]
    assert app.decide(approval, "approve", confirm=approval["payload_hash"]).status_code == 409


def test_cancel_stops_the_run(app: App) -> None:
    run, _ = app.started_run()

    response = app.client.post(f"/api/runs/{run['run_id']}/cancel", headers=app.headers())

    assert response.json()["data"]["status"] == "CANCELLED"
    assert app.client.get("/api/approvals", params={"status": "pending"}, headers=app.headers()).json()["data"] == []


def test_members_only_see_their_own_approvals() -> None:
    app = App()
    app.started_run()
    member = app.profile("Maya", "member")

    assert app.client.get("/api/approvals", headers=app.headers(member)).json()["data"] == []


def test_a_plan_needing_an_unconnected_app_reports_it_and_cannot_start() -> None:
    app = App(discord_ready=False)
    run = app.planned_run()

    assert run["missing_connectors"] == ["discord"]
    response = app.client.post(f"/api/runs/{run['run_id']}/start", headers=app.headers())
    assert response.status_code == 409
    assert response.json()["error"]["class"] == "not_connected"


def test_connectors_lists_every_app_with_its_tools(app: App) -> None:
    connectors = {c["name"]: c for c in app.client.get("/api/connectors", headers=app.headers()).json()["data"]}

    assert connectors["discord"]["ready"] is True
    assert "discord.post_message" in connectors["discord"]["tools"]
    assert connectors["google"]["ready"] is False
