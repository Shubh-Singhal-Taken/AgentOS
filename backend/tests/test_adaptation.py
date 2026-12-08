"""Adaptation: run feedback becomes memory the planner recalls, and repeated goals become recommendations.
In-memory database and synthetic goals; a finished run is simulated by setting its status in the test database."""
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentos.app import PROFILE_HEADER, TOKEN_HEADER, Settings, create_app
from agentos.db import Database
from agentos.orchestration.plan import PlanDraft, PlanStepDraft
from agentos.services import AppServices

TOKEN = "t" * 64
GOAL = "Summarise my Project Atlas notes"


class RecordingGenerator:
    def __init__(self) -> None:
        self.requests: list[Any] = []

    def generate(self, request: Any) -> PlanDraft:
        self.requests.append(request)
        return PlanDraft(summary="Read notes", steps=[
            PlanStepDraft(key="S1", title="Find notes", agent="file_data", tool="files.search",
                          args={"query": "atlas"}, depends_on=[], expected_outcome="Notes found")])


class App:
    def __init__(self) -> None:
        self.generator = RecordingGenerator()
        self.db = Database.in_memory()
        services = AppServices.create(self.db, generator_factory=lambda: self.generator,
                                      llm_status=lambda: {"configured": True}, synchronous=True)
        self.client = TestClient(create_app(Settings(token=TOKEN, port=0), services))
        self.admin = self.profile("Arjun", "admin")
        self.member = self.profile("Maya", "member")

    def profile(self, name: str, role: str) -> str:
        acting = getattr(self, "admin", None)
        response = self.client.post("/api/profiles", json={"display_name": name, "role": role},
                                    headers={TOKEN_HEADER: TOKEN, **({PROFILE_HEADER: acting} if acting else {})})
        return response.json()["data"]["profile_id"]

    def headers(self, profile_id: str) -> dict[str, str]:
        return {TOKEN_HEADER: TOKEN, PROFILE_HEADER: profile_id}

    def submit(self, profile_id: str, goal: str = GOAL) -> str:
        response = self.client.post("/api/runs", json={"goal_text": goal}, headers=self.headers(profile_id))
        return response.json()["data"]["run_id"]

    def finish(self, run_id: str) -> None:
        self.db.execute("UPDATE runs SET status = 'SUCCEEDED' WHERE run_id = ?", (run_id,))

    def rate(self, profile_id: str, run_id: str, rating: str, note: str = ""):
        return self.client.post(f"/api/runs/{run_id}/feedback", json={"rating": rating, "note": note},
                                headers=self.headers(profile_id))

    def recommended(self, profile_id: str) -> list[dict]:
        return self.client.get("/api/recommendations", headers=self.headers(profile_id)).json()["data"]


@pytest.fixture()
def app() -> App:
    return App()


def test_a_goal_is_recommended_after_the_third_run(app: App) -> None:
    app.submit(app.member)
    app.submit(app.member, f"  {GOAL.lower()} ")
    assert app.recommended(app.member) == []

    app.submit(app.member)

    suggested = app.recommended(app.member)
    assert len(suggested) == 1 and suggested[0]["runs"] == 3
    assert app.recommended(app.admin) == []  # another profile's habits are never suggested


def test_feedback_is_remembered_and_recalled_when_a_similar_goal_is_planned(app: App) -> None:
    run_id = app.submit(app.member)
    app.finish(run_id)

    rated = app.rate(app.member, run_id, "down", "The summary missed the pricing change.")
    app.submit(app.member, "Summarise the Atlas notes again")

    assert rated.status_code == 200
    recalled = app.generator.requests[-1].memories
    assert any("not helpful" in item[2] and "pricing change" in item[2] for item in recalled)
    saved = app.client.get(f"/api/runs/{run_id}/feedback", headers=app.headers(app.member)).json()["data"]
    assert saved == {"rating": "down", "note": "The summary missed the pricing change."}


def test_rating_again_replaces_the_earlier_feedback(app: App) -> None:
    run_id = app.submit(app.member)
    app.finish(run_id)

    app.rate(app.member, run_id, "down", "Too long.")
    app.rate(app.member, run_id, "up")

    items = app.client.get("/api/memory?type=feedback", headers=app.headers(app.member)).json()["data"]["items"]
    assert len(items) == 1 and "the result was helpful" in items[0]["content"]


def test_a_goal_quoting_the_feedback_wording_does_not_confuse_the_rating(app: App) -> None:
    run_id = app.submit(app.member, "Check whether the result was helpful. Then summarise Atlas")
    app.finish(run_id)

    app.rate(app.member, run_id, "down", "Too vague.")

    saved = app.client.get(f"/api/runs/{run_id}/feedback", headers=app.headers(app.member)).json()["data"]
    assert saved == {"rating": "down", "note": "Too vague."}


def test_only_the_owner_can_rate_and_only_a_finished_run(app: App) -> None:
    run_id = app.submit(app.member)

    too_early = app.rate(app.member, run_id, "up")
    app.finish(run_id)
    by_admin = app.rate(app.admin, run_id, "up")

    assert too_early.status_code == 409 and by_admin.status_code == 403


def test_the_audit_trail_keeps_the_rating_but_not_the_note(app: App) -> None:
    run_id = app.submit(app.member)
    app.finish(run_id)

    app.rate(app.member, run_id, "down", "synthetic private remark")

    audit = app.client.get(f"/api/audit?run_id={run_id}", headers=app.headers(app.member)).text
    assert "run.feedback" in audit and "synthetic private remark" not in audit
