"""W06 (part): secrets never reach memory, finished runs leave one bounded Episode, and recommendations can be
dismissed or snoozed per profile. Synthetic data only; secret-like strings are assembled at run time."""
from pathlib import Path

import pytest

import agentos.db as db_module
from agentos.catalog import MemorySaveArgs
from agentos.db import Database
from agentos.migrations import MIGRATIONS
from agentos.secret_scan import find_secret, redact_secrets
from agentos.tools.base import ToolContext, ToolError
from agentos.tools.memory import MemoryTools
from test_adaptation import GOAL, App
from test_executor import World, s

FAKE_KEY = "sk-" + "x" * 24  # shaped like a key, obviously not one


def test_secret_detection_names_the_kind_and_redacts_the_value() -> None:
    text = f"Use {FAKE_KEY} and password: {'q' * 8} for Atlas"

    assert find_secret(text) is not None
    redacted = redact_secrets(text)
    assert FAKE_KEY not in redacted and "q" * 8 not in redacted and "Atlas" in redacted


def test_memory_refuses_secrets_through_the_api_and_the_agent_tool() -> None:
    app = App()

    response = app.client.post("/api/memory", json={"type": "preference", "content": f"The Atlas key is {FAKE_KEY}"},
                               headers=app.headers(app.member))
    tools = MemoryTools(app.db)
    with pytest.raises(ToolError) as caught:
        tools.save(MemorySaveArgs(type="project", content=f"token = {'z' * 20}"),
                   ToolContext("r" * 32, "S1", app.member))

    assert response.status_code == 422 and FAKE_KEY not in response.text
    assert caught.value.error_class == "validation"
    assert app.db.query("SELECT * FROM memory_items") == []


def test_a_finished_run_leaves_one_bounded_episode_without_secrets() -> None:
    world = World([s("S1", "file_data", "files.search", {"query": "notes"})])
    world.db.execute("UPDATE runs SET goal_text = ? WHERE run_id = ?",
                     (f"Summarise Atlas notes with {FAKE_KEY} " + "padding " * 60, world.run_id))

    world.start()
    world.engine._remember_episode(world.run(), world.run().status, world.run().final_report)  # a repeat is ignored

    rows = world.db.query("SELECT * FROM memory_items WHERE type = 'episode'")
    assert len(rows) == 1 and rows[0]["source"] == f"episode:{world.run_id}"
    assert FAKE_KEY not in rows[0]["content"] and "succeeded" in rows[0]["content"]
    assert len(rows[0]["content"]) < 400


def test_a_dismissed_recommendation_does_not_come_back() -> None:
    app = App()
    for _ in range(3):
        app.submit(app.member)
    [suggested] = app.recommended(app.member)

    app.client.post(f"/api/recommendations/{suggested['goal_key']}/dismiss", headers=app.headers(app.member))
    for _ in range(2):
        app.submit(app.member)

    assert app.recommended(app.member) == []


def test_a_snoozed_recommendation_is_hidden_only_for_that_profile() -> None:
    app = App()
    for profile in (app.member, app.admin):
        for _ in range(3):
            app.submit(profile)
    [suggested] = app.recommended(app.member)

    response = app.client.post(f"/api/recommendations/{suggested['goal_key']}/snooze", json={"days": 7},
                               headers=app.headers(app.member))

    assert response.status_code == 200 and app.recommended(app.member) == []
    assert [r["goal_text"] for r in app.recommended(app.admin)] == [GOAL]
    too_long = app.client.post(f"/api/recommendations/{suggested['goal_key']}/snooze", json={"days": 90},
                               headers=app.headers(app.member))
    assert too_long.status_code == 422


def test_real_v8_database_migrates_to_v9(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "agentos-v8.sqlite3"
    with monkeypatch.context() as context:
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:8])
        legacy = Database(str(path))
        assert legacy.schema_version() == 8
        legacy.execute("INSERT INTO profiles(profile_id,display_name,role,created_at) VALUES('p1','Maya','member','t')")
        legacy.close()

    with monkeypatch.context() as context:  # exactly v8 -> v9, independent of later migrations
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:9])
        migrated = Database(str(path))

    assert migrated.schema_version() == 9
    assert migrated.query_one("SELECT display_name FROM profiles")["display_name"] == "Maya"
    assert migrated.query("SELECT * FROM recommendation_states") == []
    migrated.close()
