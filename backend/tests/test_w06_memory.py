"""W06: suggestions, similarity de-duplication, version history, usage provenance, team structure, semantic recurring
goals and reuse of plans that worked. In-memory databases, a fake embedding model and synthetic data only."""
from pathlib import Path

import pytest

import agentos.db as db_module
from agentos.catalog import MemorySaveArgs
from agentos.db import Database
from agentos.migrations import MIGRATIONS
from agentos.tools.base import ToolContext
from agentos.tools.memory import MemoryTools
from test_adaptation import GOAL, App

PREFERENCE = "Alex prefers Atlas meetings in the morning, before 11:00."


class TopicEmbedder:
    """Texts about the same topic get the same vector: a stand-in for the local model's semantic similarity."""

    TOPICS = (("atlas", "notes"), ("launch", "go-live"), ("morning", "early"))

    def embed(self, text: str) -> list[float]:
        lowered = text.lower()
        index = next((i for i, words in enumerate(self.TOPICS) if any(w in lowered for w in words)), 3)
        return [float(i == index) for i in range(384)]


def items(app: App, profile: str) -> dict:
    return app.client.get("/api/memory", headers=app.headers(profile)).json()["data"]


def add(app: App, profile: str, content: str, kind: str = "preference"):
    return app.client.post("/api/memory", json={"type": kind, "content": content}, headers=app.headers(profile))


def agent_save(app: App, profile: str, content: str, kind: str = "project") -> str:
    result = MemoryTools(app.db).save(MemorySaveArgs(type=kind, content=content), ToolContext("r" * 32, "S1", profile))
    return result.output["item_id"]


# ---- suggestions ------------------------------------------------------------------------------------------------

def test_an_agents_memory_is_a_suggestion_until_confirmed_and_never_recalled_before() -> None:
    app = App()
    item_id = agent_save(app, app.member, "Atlas launch moves to 15 January.")

    listed = items(app, app.member)
    app.submit(app.member, "Plan the Atlas launch review")

    assert listed["items"] == [] and [s["item_id"] for s in listed["suggestions"]] == [item_id]
    assert all(m[0] != item_id for m in app.generator.requests[-1].memories)
    confirmed = app.client.post(f"/api/memory/{item_id}/confirm", headers=app.headers(app.member))
    app.submit(app.member, "Plan the Atlas launch review again")
    assert confirmed.json()["data"]["status"] == "active"
    assert any(m[0] == item_id for m in app.generator.requests[-1].memories)


def test_suggestions_are_confirmed_or_dismissed_only_by_their_owner_and_never_by_an_auditor() -> None:
    app = App()
    item_id = agent_save(app, app.member, "Sam owns the Atlas launch checklist.", "team")
    auditor = app.profile("Ines", "auditor")

    by_admin = app.client.post(f"/api/memory/{item_id}/confirm", headers=app.headers(app.admin))
    by_auditor = app.client.post(f"/api/memory/{item_id}/dismiss", headers=app.headers(auditor))
    dismissed = app.client.post(f"/api/memory/{item_id}/dismiss", headers=app.headers(app.member))

    assert by_admin.status_code == 404 and by_auditor.status_code == 403
    assert dismissed.status_code == 200 and items(app, app.member)["suggestions"] == []
    again = app.client.post(f"/api/memory/{item_id}/confirm", headers=app.headers(app.member))
    assert again.status_code == 404


# ---- de-duplication ---------------------------------------------------------------------------------------------

def test_near_duplicates_are_refused_by_words_without_the_model() -> None:
    app = App()
    add(app, app.member, PREFERENCE)

    respaced = add(app, app.member, "  alex prefers atlas MEETINGS in the morning,   before 11:00. ")
    reworded = add(app, app.member, "Alex prefers Atlas meetings in the morning before 11:00")
    other_profile = add(app, app.admin, PREFERENCE)

    assert respaced.status_code == 409 and reworded.status_code == 409
    assert other_profile.status_code == 201  # never compared across profiles


def test_near_duplicates_are_refused_by_meaning_with_the_model() -> None:
    app = App()
    app.db.embedder = TopicEmbedder()
    first = add(app, app.member, "Atlas launch is on 15 January.", "project").json()["data"]

    same_meaning = add(app, app.member, "The Atlas go-live date is the fifteenth of January.", "project")
    different = add(app, app.member, "Alex prefers early calls.", "project")
    second_save = agent_save(app, app.member, "Atlas go-live: 15 Jan.")

    assert same_meaning.status_code == 409 and different.status_code == 201
    assert second_save == first["item_id"]  # the existing item: nothing new is suggested
    assert items(app, app.member)["suggestions"] == []


# ---- history ----------------------------------------------------------------------------------------------------

def test_edits_keep_history_and_an_earlier_version_can_be_restored() -> None:
    app = App()
    item_id = add(app, app.member, "Atlas review on Mondays.", "project").json()["data"]["item_id"]
    for text in ("Atlas review on Tuesdays.", "Atlas review on Fridays."):
        app.client.post(f"/api/memory/{item_id}", json={"type": "project", "content": text},
                        headers=app.headers(app.member))

    history = app.client.get(f"/api/memory/{item_id}/history", headers=app.headers(app.member)).json()["data"]
    oldest = history["versions"][-1]
    restored = app.client.post(f"/api/memory/{item_id}/restore/{oldest['version_id']}",
                               headers=app.headers(app.member)).json()["data"]

    assert [v["content"] for v in history["versions"]] == ["Atlas review on Tuesdays.", "Atlas review on Mondays."]
    assert restored["content"] == "Atlas review on Mondays."
    after = app.client.get(f"/api/memory/{item_id}/history", headers=app.headers(app.member)).json()["data"]
    assert after["versions"][0]["content"] == "Atlas review on Fridays." and after["versions"][0]["change"] == "restored"
    assert app.client.get(f"/api/memory/{item_id}/history", headers=app.headers(app.admin)).status_code == 404


def test_forgetting_an_item_forgets_its_history() -> None:
    app = App()
    item_id = add(app, app.member, "Atlas budget is 10k.", "project").json()["data"]["item_id"]
    app.client.post(f"/api/memory/{item_id}", json={"type": "project", "content": "Atlas budget is 12k."},
                    headers=app.headers(app.member))

    app.client.delete(f"/api/memory/{item_id}", headers=app.headers(app.member))

    assert app.db.query("SELECT * FROM memory_versions WHERE item_id = ?", (item_id,)) == []


# ---- usage provenance -------------------------------------------------------------------------------------------

def test_the_items_a_run_used_are_recorded_and_visible_both_ways() -> None:
    app = App()
    item_id = add(app, app.member, PREFERENCE).json()["data"]["item_id"]

    run_id = app.submit(app.member, "Set up an Atlas sync with Alex in the morning")

    usage = app.client.get(f"/api/memory/{item_id}/usage", headers=app.headers(app.member)).json()["data"]
    used = app.client.get(f"/api/runs/{run_id}/memory", headers=app.headers(app.member)).json()["data"]
    assert [u["run_id"] for u in usage] == [run_id]
    assert [u["item_id"] for u in used] == [item_id]
    other = app.profile("Daniel", "member")
    assert app.client.get(f"/api/runs/{run_id}/memory", headers=app.headers(other)).status_code == 403
    as_admin = app.client.get(f"/api/runs/{run_id}/memory", headers=app.headers(app.admin)).json()["data"]
    assert as_admin == [{"item_id": item_id, "type": "preference", "forgotten": False}]  # never the member's text


# ---- team structure ---------------------------------------------------------------------------------------------

def team(app: App, profile: str, **fields):
    return app.client.post("/api/team", json=fields, headers=app.headers(profile))


def test_team_members_are_validated_and_reporting_lines_cannot_loop() -> None:
    app = App()
    maya = team(app, app.member, name="Maya Chen", role="Product lead", email="maya@example.com",
                timezone="Europe/London").json()["data"]
    sam = team(app, app.member, name="Sam Okafor", role="Design", handle="@sam",
               reports_to=maya["member_id"]).json()["data"]

    loop = app.client.post(f"/api/team/{maya['member_id']}", json={"name": "Maya Chen", "reports_to": sam["member_id"]},
                           headers=app.headers(app.member))
    bad = [team(app, app.member, name="X", email="a@b.com, c@d.com"),
           team(app, app.member, name="Y", timezone="Mars/Olympus"),
           team(app, app.member, name="Z", role="password: " + "q" * 10)]

    assert loop.status_code == 422 and "loop" in loop.json()["error"]["message"]
    assert [r.status_code for r in bad] == [422, 422, 422]
    assert app.client.get("/api/team", headers=app.headers(app.admin)).json()["data"] == []  # per profile
    app.client.delete(f"/api/team/{maya['member_id']}", headers=app.headers(app.member))
    [left] = app.client.get("/api/team", headers=app.headers(app.member)).json()["data"]
    assert left["name"] == "Sam Okafor" and left["reports_to"] is None


def test_planning_recalls_the_team_members_a_goal_mentions() -> None:
    app = App()
    team(app, app.member, name="Sam Okafor", role="Design lead", email="sam@example.com", timezone="Europe/London")
    team(app, app.member, name="Priya Nair", role="Finance")

    app.submit(app.member, "Set up a 30-minute sync with Sam next week")

    recalled = [m for m in app.generator.requests[-1].memories if m[3].startswith("team:")]
    assert len(recalled) == 1
    assert "sam@example.com" in recalled[0][2] and "Europe/London" in recalled[0][2]


# ---- recurring goals and plan reuse ------------------------------------------------------------------------------

def test_recurring_goals_are_grouped_by_similar_wording_not_only_exact_text() -> None:
    app = App()
    for goal in (GOAL, "Summarise the Project Atlas notes please", "summarise project atlas notes today"):
        app.submit(app.member, goal)

    [suggested] = app.recommended(app.member)

    assert suggested["runs"] == 3 and suggested["matched_by"] == "words"


def test_recurring_goals_are_grouped_by_meaning_with_the_model_and_a_dismissal_covers_the_group() -> None:
    app = App()
    app.db.embedder = TopicEmbedder()
    for goal in ("Summarise my Atlas notes", "Give me a recap of the Atlas notes", "Brief me on Atlas notes"):
        app.submit(app.member, goal)
    [suggested] = app.recommended(app.member)
    assert suggested["runs"] == 3 and suggested["matched_by"] == "meaning"

    app.client.post(f"/api/recommendations/{suggested['goal_key']}/dismiss", headers=app.headers(app.member))
    app.submit(app.member, "What do my Atlas notes say?")

    assert app.recommended(app.member) == []


def test_a_plan_that_succeeded_for_a_similar_goal_is_offered_to_the_planner() -> None:
    app = App()
    failed = app.submit(app.member, "Summarise my Project Atlas notes for the board")
    succeeded = app.submit(app.member, GOAL)
    app.finish(succeeded)

    app.submit(app.member, "Summarise my Project Atlas notes again")

    plans = [m for m in app.generator.requests[-1].memories if m[3].startswith("plan:")]
    assert [m[0] for m in plans] == [succeeded] and failed not in plans[0][3]
    assert "files.search" in plans[0][2] and "Find notes" in plans[0][2]


def test_real_v9_database_migrates_to_v10_keeping_memory_active(tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "agentos-v9.sqlite3"
    with monkeypatch.context() as context:
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:9])
        legacy = Database(str(path))
        assert legacy.schema_version() == 9
        legacy.execute("INSERT INTO profiles(profile_id,display_name,role,created_at) VALUES('p1','Maya','member','t')")
        legacy.execute("INSERT INTO memory_items(item_id,profile_id,type,content,source,created_at,updated_at) "
                       "VALUES('m1','p1','preference','Mornings','manual','t','t')")
        legacy.close()

    with monkeypatch.context() as context:
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:10])
        migrated = Database(str(path))

    assert migrated.schema_version() == 10
    assert migrated.query_one("SELECT status FROM memory_items WHERE item_id='m1'")["status"] == "active"
    for table in ("memory_versions", "memory_usage", "team_members"):
        assert migrated.query(f"SELECT * FROM {table}") == []
    migrated.close()
