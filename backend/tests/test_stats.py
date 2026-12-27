"""Weekly stats: only verified work is counted, and the time saved is an estimate the person can tune.
In-memory database and synthetic goals; finished steps are simulated by setting their status in the test database."""
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from agentos.app import PROFILE_HEADER, TOKEN_HEADER, Settings, create_app
from agentos.db import Database
from agentos.orchestration.plan import PlanDraft, PlanStepDraft
from agentos.services import AppServices
from agentos.stats import DEFAULT_MINUTES, WRITING, load_estimates, save_estimates, week_stats

TOKEN = "t" * 64


class TwoStepGenerator:
    def generate(self, request: object) -> PlanDraft:
        return PlanDraft(summary="Read mail, then write", steps=[
            PlanStepDraft(key="S1", title="Find mail", agent="communication", tool="gmail.search",
                          args={"query": "atlas"}, depends_on=[], expected_outcome="Mail found"),
            PlanStepDraft(key="S2", title="Summarise", agent="research", tool=None, args={}, depends_on=["S1"],
                          expected_outcome="A summary")])


class App:
    def __init__(self) -> None:
        self.db = Database.in_memory()
        services = AppServices.create(self.db, generator_factory=TwoStepGenerator,
                                      llm_status=lambda: {"configured": True}, synchronous=True)
        self.client = TestClient(create_app(Settings(token=TOKEN, port=0), services))
        self.admin = self._profile("Arjun", "admin")
        self.member = self._profile("Maya", "member")

    def _profile(self, name: str, role: str) -> str:
        acting = getattr(self, "admin", None)
        response = self.client.post("/api/profiles", json={"display_name": name, "role": role},
                                    headers={TOKEN_HEADER: TOKEN, **({PROFILE_HEADER: acting} if acting else {})})
        return response.json()["data"]["profile_id"]

    def headers(self, profile_id: str) -> dict[str, str]:
        return {TOKEN_HEADER: TOKEN, PROFILE_HEADER: profile_id}

    def run(self, profile_id: str, *, status: str = "SUCCEEDED", steps: tuple[str, ...] = ("succeeded", "succeeded"),
            created_at: str | None = None) -> str:
        response = self.client.post("/api/runs", json={"goal_text": "Summarise the Atlas mail"},
                                    headers=self.headers(profile_id))
        run_id = response.json()["data"]["run_id"]
        self.db.execute("UPDATE runs SET status = ? WHERE run_id = ?", (status, run_id))
        if created_at:
            self.db.execute("UPDATE runs SET created_at = ? WHERE run_id = ?", (created_at, run_id))
        for key, step_status in zip(("S1", "S2"), steps, strict=True):
            self.db.execute("UPDATE plan_steps SET status = ? WHERE run_id = ? AND step_key = ?",
                            (step_status, run_id, key))
        return run_id


@pytest.fixture()
def app() -> App:
    return App()


def _now() -> datetime:
    return datetime.now(UTC) + timedelta(seconds=1)


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def test_only_verified_steps_count_and_time_saved_is_their_estimate(app: App) -> None:
    app.run(app.member)
    app.run(app.member, status="PARTIALLY_SUCCEEDED", steps=("succeeded", "failed"))
    app.run(app.member, status="FAILED", steps=("failed", "skipped"))

    stats = week_stats(app.db, app.member, _now())

    assert stats["runs"] == {"succeeded": 1, "partly_succeeded": 1, "failed": 1, "total": 3}
    assert stats["steps_automated"] == 3  # two from the first run, one from the second; failed steps never count
    expected = 2 * DEFAULT_MINUTES["gmail.search"] + DEFAULT_MINUTES[WRITING]
    assert stats["estimated_minutes_saved"] == expected
    assert {row["tool"]: row["steps"] for row in stats["by_tool"]} == {"gmail.search": 2, WRITING: 1}
    assert stats["is_estimate"] is True and "estimate" in stats["method"].lower()


def test_runs_older_than_a_week_and_other_profiles_are_left_out(app: App) -> None:
    app.run(app.member, created_at=_iso(datetime.now(UTC) - timedelta(days=8)))
    app.run(app.admin)

    stats = week_stats(app.db, app.member, _now())

    assert stats["runs"]["total"] == 0 and stats["steps_automated"] == 0
    assert stats["estimated_minutes_saved"] == 0


def test_replaced_steps_are_not_counted(app: App) -> None:
    run_id = app.run(app.member)
    app.db.execute("UPDATE plan_steps SET superseded_by = 'R1' WHERE run_id = ? AND step_key = 'S1'", (run_id,))

    assert week_stats(app.db, app.member, _now())["steps_automated"] == 1


def test_approvals_given_counts_only_this_persons_approvals_in_the_week(app: App) -> None:
    run_id = app.run(app.member)
    now = _iso(datetime.now(UTC))
    for approval_id, status, decided_by in (("a1", "approved", app.member), ("a2", "rejected", app.member),
                                            ("a3", "approved", app.admin)):
        app.db.execute("INSERT INTO approvals (approval_id, run_id, step_key, payload_json, payload_hash, status,"
                       " requested_at, expires_at, decided_at, decided_by) VALUES (?, ?, 'S1', '{}', 'h', ?, ?, ?, ?, ?)",
                       (approval_id, run_id, status, now, now, now, decided_by))

    assert week_stats(app.db, app.member, _now())["approvals_given"] == 1


def test_estimates_are_per_profile_and_change_the_total(app: App) -> None:
    app.run(app.member)
    save_estimates(app.db, app.member, {"gmail.search": 10, WRITING: 0})

    stats = week_stats(app.db, app.member, _now())

    assert stats["estimated_minutes_saved"] == 10  # one gmail.search step at 10, one writing step at 0
    assert load_estimates(app.db, app.admin)["gmail.search"] == DEFAULT_MINUTES["gmail.search"]


def test_estimates_reject_unknown_tools_and_out_of_range_minutes(app: App) -> None:
    with pytest.raises(ValueError, match="no tool"):
        save_estimates(app.db, app.member, {"gmail.teleport": 3})
    with pytest.raises(ValueError, match="0 to 120"):
        save_estimates(app.db, app.member, {"gmail.search": 500})


def test_week_route_and_estimates_route(app: App) -> None:
    app.run(app.member)

    week = app.client.get("/api/stats/week", headers=app.headers(app.member)).json()
    saved = app.client.put("/api/stats/estimates", json={"minutes": {"gmail.search": 7}},
                           headers=app.headers(app.member)).json()
    bad = app.client.put("/api/stats/estimates", json={"minutes": {"nope.tool": 7}}, headers=app.headers(app.member))

    assert week["ok"] and week["data"]["steps_automated"] == 2
    assert saved["ok"] and saved["data"]["gmail.search"] == 7
    assert bad.status_code == 422
    audit = app.db.query("SELECT event_type FROM audit_events WHERE event_type = 'stats.estimates_changed'")
    assert len(audit) == 1


def test_deleting_a_profile_removes_its_estimates(app: App) -> None:
    from agentos.privacy import delete_profile
    from agentos.stats import ESTIMATES_KEY

    save_estimates(app.db, app.member, {"gmail.search": 9})
    delete_profile(app.db, app.member)

    assert app.db.query_one("SELECT 1 FROM settings WHERE key = ?",
                            (ESTIMATES_KEY.format(profile_id=app.member),)) is None
