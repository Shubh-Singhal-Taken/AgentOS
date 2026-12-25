"""W07: privacy and security. Audit minimisation, free-text secret redaction, deterministic financial blocking, run and
profile deletion, versioned policy, cross-profile authorization, malformed input and on-disk recovery. Synthetic data,
in-memory or temporary databases, and no real connector is called."""
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import agentos.db as db_module
from agentos.app import Settings, create_app
from agentos.audit import AuditLog
from agentos.db import Database
from agentos.governance import Role, financial_action
from agentos.memory_store import MemoryStore
from agentos.migrations import MIGRATIONS
from agentos.orchestration.idempotency import ActionLedger
from agentos.privacy import args_summary, excerpt
from agentos.secret_scan import REDACTED, find_secret, redact_secrets
from agentos.services import AppServices
from test_adaptation import GOAL, TOKEN, App, RecordingGenerator

LONG_GOAL = ("Summarise my Project Atlas notes from the last quarter, including every pricing decision, the launch "
             "timeline, the open risks Alex raised and the hiring plan for the platform team")


@pytest.fixture()
def app() -> App:
    return App()


def audit_rows(app: App) -> list[dict]:
    return [dict(r) for r in app.db.query("SELECT event_type, payload_json FROM audit_events ORDER BY seq")]


def finished_run(app: App, profile: str, goal: str = GOAL) -> str:
    """A finished run with an approval, a tool call, an attempt, an Episode, a rating and a confirmed memory item."""
    run_id = app.submit(profile, goal)
    app.finish(run_id)
    app.db.execute("INSERT INTO approvals (approval_id, run_id, step_key, payload_json, payload_hash, status, "
                   "requested_at, expires_at) VALUES (?, ?, 'S1', '{}', ?, 'approved', 't', 't')",
                   (run_id[::-1], run_id, "h" * 64))
    app.db.execute("INSERT INTO tool_calls (call_id, run_id, step_key, tool, args_hash, status, started_at) "
                   "VALUES (?, ?, 'S1', 'files.search', ?, 'succeeded', 't')", (run_id[:16] + "c" * 16, run_id, "a" * 64))
    ActionLedger(app.db).begin("k" * 64, run_id, "S1", "files.search", "h" * 64, None)
    store = MemoryStore(app.db)
    store.create(profile, "episode", f"Ran: {goal}", f"episode:{run_id}")
    store.create(profile, "project", f"Atlas launches in March ({goal[:12]})", f"run:{run_id}")  # confirmed: kept
    app.rate(profile, run_id, "up", "Great summary")
    return run_id


def count(app: App, table: str, where: str, params: tuple) -> int:
    return int(app.db.query_one(f"SELECT COUNT(*) AS n FROM {table} WHERE {where}", params)["n"])


# ---- audit minimisation and secret redaction ------------------------------------------------------------------------

def test_the_audit_trail_keeps_an_excerpt_and_fingerprint_of_a_goal_not_the_goal(app: App) -> None:
    app.submit(app.member, LONG_GOAL)

    created = next(json.loads(r["payload_json"]) for r in audit_rows(app) if r["event_type"] == "run.created")

    assert created["goal"].endswith("…") and len(created["goal"]) <= 80
    assert created["goal_chars"] == len(LONG_GOAL)
    assert created["goal_sha256"] == hashlib.sha256(LONG_GOAL.encode()).hexdigest()
    assert all("hiring plan for the platform team" not in r["payload_json"] for r in audit_rows(app))


def test_a_secret_typed_into_a_goal_never_reaches_the_audit_trail(app: App) -> None:
    token = "ghp_" + "A1b2C3d4" * 5
    app.submit(app.member, f"Summarise Atlas notes and remember my token {token}")

    assert all(token not in r["payload_json"] for r in audit_rows(app))
    assert any(REDACTED in r["payload_json"] for r in audit_rows(app) if r["event_type"] == "run.created")


def test_long_approval_arguments_become_an_excerpt_length_and_fingerprint() -> None:
    body = "Hi team, here is the full Atlas agenda: pricing review, launch date, hiring, risks and budget."

    summary = args_summary({"channel": "atlas-dev", "content": body, "count": 3})

    assert summary["channel"] == "atlas-dev" and summary["count"] == 3
    assert summary["content"]["chars"] == len(body)
    assert summary["content"]["sha256"] == hashlib.sha256(body.encode()).hexdigest()
    assert body not in json.dumps(summary)


@pytest.mark.parametrize(("text", "kind"), [
    ("my card is 4111 1111 1111 1111 thanks", "payment card number"),
    ("charge 5555555555554444 now", "payment card number"),
    ("db at postgres://atlas:hunter22@db.internal/app", "credentials in a URL"),
    ("the password is Tr0ub4dor&3", "password"),
    ("hook https://hooks.slack.com/services/T000/B000/XXXXXXXXXXXXXXXXXXXXXXXX", "Slack webhook"),
    ("key sk_live_" + "a1B2c3D4e5F6g7H8", "Stripe key"),
])
def test_more_kinds_of_secret_are_found_and_redacted(text: str, kind: str) -> None:
    assert find_secret(text) == kind
    assert REDACTED in redact_secrets(text)


@pytest.mark.parametrize("text", [
    "Slack permalink p1764760000000300 for the thread",  # a Slack timestamp, not a card
    "Order 4111 1111 1111 1112 failed the checksum",     # fails the Luhn check
    "Meet at 10:30 in room 4 with 12 people",
    "Summarise https://example.com/docs/atlas",
])
def test_ordinary_numbers_and_links_are_not_mistaken_for_secrets(text: str) -> None:
    assert find_secret(text) is None
    assert redact_secrets(text) == text


def test_an_excerpt_is_bounded_and_redacted() -> None:
    assert excerpt("x" * 500, 80) == "x" * 79 + "…"
    assert "AKIA" not in (excerpt("use " + "AKIA" + "ABCDEFGHIJKLMNOP" + " for s3") or "")
    assert excerpt(None) is None


# ---- deterministic financial blocking -------------------------------------------------------------------------------

@pytest.mark.parametrize("goal", [
    "Pay $500 to Sam for the offsite",
    "Send Alex $50",
    "Summarise the budget thread and then transfer the funds to the vendor",
    "Wire 2,000 dollars to the contractor",
    "Pay the invoice from Atlas Supplies",
    "Buy 10 shares of AAPL",
    "Please make a payment of 300 euros to the venue",
    "Purchase the conference tickets for $1,200",
])
def test_a_goal_that_asks_to_move_money_is_refused_before_planning(app: App, goal: str) -> None:
    before = len(app.generator.requests)

    response = app.client.post("/api/runs", json={"goal_text": goal}, headers=app.headers(app.member))

    assert response.status_code == 403
    assert response.json()["error"]["class"] == "policy_denied"
    assert len(app.generator.requests) == before  # no model saw it
    assert count(app, "runs", "1 = 1", ()) == 0
    assert any(r["event_type"] == "policy.financial_blocked" for r in audit_rows(app))


@pytest.mark.parametrize("goal", [
    "Email Alex asking them to pay the invoice by Friday",
    "Summarise the Q3 budget thread in #finance",
    "Send a payment reminder draft to the client",
    "Find the invoice PDF in my Atlas folder",
    "Send Sam the meeting agenda",
])
def test_a_goal_that_only_mentions_money_is_allowed(app: App, goal: str) -> None:
    assert financial_action(goal) is None
    response = app.client.post("/api/runs", json={"goal_text": goal}, headers=app.headers(app.member))

    assert response.status_code == 201


def test_a_clarification_answer_cannot_add_a_payment(app: App) -> None:
    run_id = app.submit(app.member)
    app.db.execute("UPDATE runs SET status = 'CLARIFYING', pending_question = 'Anything else?' WHERE run_id = ?",
                   (run_id,))

    response = app.client.post(f"/api/runs/{run_id}/clarifications", json={"answer": "Yes, pay $200 to Sam"},
                               headers=app.headers(app.member))

    assert response.status_code == 403
    assert response.json()["error"]["class"] == "policy_denied"
    assert app.db.query_one("SELECT status FROM runs WHERE run_id = ?", (run_id,))["status"] == "CLARIFYING"


# ---- run deletion ---------------------------------------------------------------------------------------------------

def test_the_owner_deletes_a_finished_run_and_everything_derived_from_it(app: App) -> None:
    run_id = finished_run(app, app.member)
    other = finished_run(app, app.member, "Summarise the hiring plan")

    response = app.client.delete(f"/api/runs/{run_id}", headers=app.headers(app.member))

    assert response.status_code == 200, response.text
    for table in ("runs", "plan_steps", "approvals", "tool_calls", "action_attempts"):
        assert count(app, table, "run_id = ?", (run_id,)) == 0
    assert count(app, "memory_items", "source LIKE ?", (f"%{run_id}%",)) == 1  # only the confirmed item stays
    assert count(app, "runs", "run_id = ?", (other,)) == 1  # nothing else touched
    assert count(app, "memory_items", "source = ?", (f"episode:{other}",)) == 1
    verify = app.client.post("/api/audit/verify", headers=app.headers(app.admin)).json()["data"]
    assert verify["verified"] is True
    assert any(r["event_type"] == "run.deleted" for r in audit_rows(app))


def test_only_the_owner_can_delete_a_run(app: App) -> None:
    run_id = finished_run(app, app.member)

    for profile in (app.admin, app.profile("Sam", "member")):
        response = app.client.delete(f"/api/runs/{run_id}", headers=app.headers(profile))
        assert response.status_code == 403
    assert count(app, "runs", "run_id = ?", (run_id,)) == 1


def test_a_run_in_progress_cannot_be_deleted(app: App) -> None:
    run_id = app.submit(app.member)
    app.db.execute("UPDATE runs SET status = 'RUNNING' WHERE run_id = ?", (run_id,))

    response = app.client.delete(f"/api/runs/{run_id}", headers=app.headers(app.member))

    assert response.status_code == 409
    assert count(app, "runs", "run_id = ?", (run_id,)) == 1


# ---- profile deletion -----------------------------------------------------------------------------------------------

def delete_profile(app: App, acting: str, target: str, name: str):
    return app.client.request("DELETE", f"/api/profiles/{target}", json={"confirm_name": name},
                              headers=app.headers(acting))


def test_an_admin_deletes_a_profile_with_all_its_data_and_nothing_else(app: App) -> None:
    sam = app.profile("Sam", "member")
    mine, theirs = finished_run(app, app.member), finished_run(app, sam)
    app.client.post("/api/team", json={"name": "Alex Rivera"}, headers=app.headers(app.member))
    app.client.post("/api/team", json={"name": "Priya Shah"}, headers=app.headers(sam))

    response = delete_profile(app, app.admin, app.member, "Maya")

    assert response.status_code == 200, response.text
    assert count(app, "profiles", "profile_id = ?", (app.member,)) == 0
    for table in ("runs", "memory_items", "team_members", "recommendation_states"):
        assert count(app, table, "profile_id = ?", (app.member,)) == 0
    assert count(app, "approvals", "run_id = ?", (mine,)) == 0
    assert count(app, "runs", "run_id = ?", (theirs,)) == 1
    assert count(app, "team_members", "profile_id = ?", (sam,)) == 1
    assert count(app, "memory_items", "profile_id = ?", (sam,)) >= 2
    assert app.client.post("/api/audit/verify", headers=app.headers(app.admin)).json()["data"]["verified"] is True


def test_profile_deletion_needs_an_admin_and_the_exact_name(app: App) -> None:
    sam = app.profile("Sam", "member")

    assert delete_profile(app, app.member, sam, "Sam").status_code == 403
    assert delete_profile(app, app.admin, sam, "sam").status_code == 422
    assert count(app, "profiles", "profile_id = ?", (sam,)) == 1


def test_the_last_admin_and_a_busy_profile_cannot_be_deleted(app: App) -> None:
    assert delete_profile(app, app.admin, app.admin, "Arjun").status_code == 409
    run_id = app.submit(app.member)
    app.db.execute("UPDATE runs SET status = 'WAITING_FOR_APPROVAL' WHERE run_id = ?", (run_id,))

    assert delete_profile(app, app.admin, app.member, "Maya").status_code == 409
    assert count(app, "profiles", "1 = 1", ()) == 2


def test_an_admin_can_delete_another_admin_when_one_remains(app: App) -> None:
    second = app.profile("Lee", "admin")

    assert delete_profile(app, second, app.admin, "Arjun").status_code == 200
    roles = [p["role"] for p in app.client.get("/api/profiles", headers=app.headers(second)).json()["data"]]
    assert roles.count("admin") == 1


# ---- versioned governance policy ------------------------------------------------------------------------------------

def set_policy(app: App, acting: str, overrides: dict, minutes: int = 15):
    return app.client.post("/api/settings/policy", json={"overrides": overrides, "approval_expiry_minutes": minutes},
                           headers=app.headers(acting))


def test_every_policy_change_is_a_new_version_and_can_be_restored(app: App) -> None:
    assert set_policy(app, app.admin, {"files.search": "write"}).status_code == 200
    assert set_policy(app, app.admin, {}, 30).status_code == 200

    history = app.client.get("/api/settings/policy/history", headers=app.headers(app.member)).json()["data"]
    assert [v["version"] for v in history] == [2, 1]
    assert history[1]["policy"]["overrides"] == {"files.search": "write"}
    assert history[0]["changed_by"] == app.admin

    restored = app.client.post("/api/settings/policy/restore/1", headers=app.headers(app.admin))
    assert restored.status_code == 200, restored.text
    policy = restored.json()["data"]["settings"]["policy"]
    assert policy["version"] == 3 and policy["approval_expiry_minutes"] == 15
    assert next(t for t in policy["tools"] if t["name"] == "files.search")["effective"] == "write"
    latest = app.client.get("/api/settings/policy/history", headers=app.headers(app.admin)).json()["data"][0]
    assert latest["restored_from"] == 1


def test_only_an_admin_restores_and_history_cannot_be_rewritten(app: App) -> None:
    set_policy(app, app.admin, {"files.search": "write"})

    assert app.client.post("/api/settings/policy/restore/1", headers=app.headers(app.member)).status_code == 403
    assert app.client.post("/api/settings/policy/restore/99", headers=app.headers(app.admin)).status_code == 404
    with pytest.raises(Exception, match="append-only"):
        app.db.execute("UPDATE policy_versions SET policy_json = '{}'")
    with pytest.raises(Exception, match="append-only"):
        app.db.execute("DELETE FROM policy_versions")


def test_a_restored_version_can_never_lower_a_tier(app: App) -> None:
    lowered = json.dumps({"overrides": {"slack.post_message": "read"}, "approval_expiry_minutes": 15})
    app.db.execute("INSERT INTO policy_versions (policy_json, changed_by, changed_at) VALUES (?, NULL, 't')", (lowered,))

    response = app.client.post("/api/settings/policy/restore/1", headers=app.headers(app.admin))

    assert response.status_code == 409
    assert "never lower" in response.json()["error"]["message"]


def test_real_v10_database_migrates_to_v11_keeping_the_policy_as_version_one(tmp_path: Path,
                                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "agentos-v10.sqlite3"
    saved = json.dumps({"overrides": {"files.search": "write"}, "approval_expiry_minutes": 20})
    with monkeypatch.context() as context:
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:10])
        legacy = Database(str(path))
        assert legacy.schema_version() == 10
        legacy.execute("INSERT INTO settings (key, value_json, updated_at) VALUES ('governance.policy', ?, 't0')",
                       (saved,))
        legacy.close()

    with monkeypatch.context() as context:
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:11])
        migrated = Database(str(path))

    assert migrated.schema_version() == 11
    row = migrated.query_one("SELECT * FROM policy_versions")
    assert (row["version"], json.loads(row["policy_json"]), row["changed_at"]) == (1, json.loads(saved), "t0")
    migrated.close()


# ---- cross-profile authorization ------------------------------------------------------------------------------------

def test_another_member_cannot_read_or_change_anything_private_to_a_profile(app: App) -> None:
    run_id = finished_run(app, app.member)
    item = app.client.post("/api/memory", json={"type": "preference", "content": "Maya prefers mornings"},
                           headers=app.headers(app.member)).json()["data"]["item_id"]
    member_id = app.client.post("/api/team", json={"name": "Alex Rivera"},
                                headers=app.headers(app.member)).json()["data"]["member_id"]
    approval_id = run_id[::-1]
    sam = app.profile("Sam", "member")
    attempts = [
        ("GET", f"/api/runs/{run_id}", None), ("POST", f"/api/runs/{run_id}/start", None),
        ("POST", f"/api/runs/{run_id}/cancel", None), ("DELETE", f"/api/runs/{run_id}", None),
        ("POST", f"/api/runs/{run_id}/clarifications", {"answer": "x"}),
        ("POST", f"/api/runs/{run_id}/feedback", {"rating": "down"}), ("GET", f"/api/runs/{run_id}/feedback", None),
        ("GET", f"/api/runs/{run_id}/memory", None), ("POST", f"/api/runs/{run_id}/steps/S1/retry", None),
        ("GET", f"/api/approvals/{approval_id}", None),
        ("POST", f"/api/approvals/{approval_id}/decision", {"decision": "approve", "payload_hash": "h" * 64}),
        ("POST", f"/api/memory/{item}", {"type": "preference", "content": "Changed"}),
        ("DELETE", f"/api/memory/{item}", None), ("POST", f"/api/memory/{item}/confirm", None),
        ("POST", f"/api/memory/{item}/dismiss", None), ("GET", f"/api/memory/{item}/history", None),
        ("GET", f"/api/memory/{item}/usage", None), ("POST", f"/api/memory/{item}/restore/{'0' * 32}", None),
        ("POST", f"/api/team/{member_id}", {"name": "Eve"}), ("DELETE", f"/api/team/{member_id}", None),
        ("DELETE", f"/api/profiles/{app.member}", {"confirm_name": "Maya"}),
        ("POST", "/api/settings/policy/restore/1", None),
    ]

    for method, url, body in attempts:
        response = app.client.request(method, url, json=body, headers=app.headers(sam))
        assert response.status_code in (403, 404, 409, 422), (method, url, response.status_code)
        assert response.json()["ok"] is False

    assert count(app, "runs", "run_id = ?", (run_id,)) == 1
    assert app.db.query_one("SELECT content FROM memory_items WHERE item_id = ?", (item,))["content"] == \
        "Maya prefers mornings"
    assert count(app, "team_members", "member_id = ?", (member_id,)) == 1


# ---- malformed input ------------------------------------------------------------------------------------------------

RUN = "a" * 32


@pytest.mark.parametrize(("method", "url", "body"), [
    ("POST", "/api/runs", {"goal_text": 5}),
    ("POST", "/api/runs", {"goal_text": "x" * 100_000}),
    ("POST", "/api/runs", {}),
    ("POST", "/api/runs", "not json"),
    ("POST", "/api/runs", [1, 2, 3]),
    ("GET", "/api/runs?limit=0", None),
    ("GET", "/api/runs?limit=abc", None),
    ("GET", "/api/runs/not-a-run-id", None),
    ("GET", "/api/runs/" + "Z" * 32, None),
    ("POST", f"/api/runs/{RUN}/feedback", {"rating": "meh"}),
    ("POST", f"/api/runs/{RUN}/clarifications", {"answer": ""}),
    ("POST", f"/api/runs/{RUN}/steps/S1;DROP/retry", None),
    ("POST", "/api/memory", {"type": "nonsense", "content": "a"}),
    ("POST", "/api/memory", {"type": "preference", "content": "x" * 50_000}),
    ("POST", "/api/team", {"name": ""}),
    ("POST", "/api/team", {"name": "Alex", "reports_to": "not-an-id"}),
    ("POST", "/api/settings/policy", {"overrides": {"x": "y"}, "approval_expiry_minutes": "soon"}),
    ("POST", "/api/settings/policy/restore/0", None),
    ("POST", "/api/settings/policy/restore/abc", None),
    ("POST", "/api/approvals/xyz/decision", {"decision": "approve"}),
    ("POST", "/api/recommendations/zz/dismiss", None),
    ("POST", f"/api/recommendations/{RUN}/snooze", {"days": 365}),
    ("DELETE", f"/api/profiles/{RUN}", None),
    ("GET", "/api/audit?limit=99999", None),
    ("GET", "/api/no-such-route", None),
])
def test_malformed_requests_get_a_safe_4xx_never_a_500(app: App, method: str, url: str, body: object) -> None:
    if isinstance(body, str):
        kwargs = {"content": body, "headers": {**app.headers(app.member), "content-type": "application/json"}}
    else:
        kwargs = {"json": body, "headers": app.headers(app.member)}

    response = app.client.request(method, url, **kwargs)

    assert 400 <= response.status_code < 500, (url, response.status_code, response.text)
    assert response.json()["ok"] is False
    assert "Traceback" not in response.text


# ---- interrupted process, real file ---------------------------------------------------------------------------------

def test_a_restart_after_a_crash_recovers_from_the_file_without_repeating_an_action(tmp_path: Path) -> None:
    path = str(tmp_path / "agentos.sqlite3")
    db = Database(path)
    services = AppServices.create(db, generator_factory=RecordingGenerator, llm_status=lambda: {"configured": True},
                                  synchronous=True)
    owner = services.profiles.create("Arjun", Role.ADMIN)
    planning = services.planning.submit_goal(owner, GOAL).run_id
    acting = services.planning.submit_goal(owner, "Summarise the hiring plan").run_id
    db.execute("UPDATE runs SET status = 'PLANNING' WHERE run_id = ?", (planning,))
    db.execute("UPDATE runs SET status = 'RUNNING', started_at = 't' WHERE run_id = ?", (acting,))
    ActionLedger(db).begin("k" * 64, acting, "S1", "discord.post_message", "h" * 64, None)
    db.close()  # the process dies here

    reopened = Database(path)
    services = AppServices.create(reopened, generator_factory=RecordingGenerator,
                                  llm_status=lambda: {"configured": True}, synchronous=True)
    with TestClient(create_app(Settings(token=TOKEN, port=0), services)):  # start-up runs the recovery
        pass

    assert reopened.query_one("SELECT status FROM runs WHERE run_id = ?", (planning,))["status"] == "FAILED"
    attempts = reopened.query("SELECT status FROM action_attempts WHERE run_id = ?", (acting,))
    assert [a["status"] for a in attempts] == ["uncertain"]  # never re-sent, never claimed as failed or done
    assert services.audit.verify().verified is True
    reopened.close()


@pytest.mark.parametrize("url", [
    "/api/connectors/google/connect", "/api/connectors/google/disconnect", "/api/connectors/slack/disconnect",
    "/api/connectors/github/connect", "/api/connectors/github/disconnect", "/api/connectors/discord/disconnect",
])
def test_only_an_admin_can_change_integrations(app: App, url: str) -> None:
    auditor = app.profile("Ines", "auditor")

    for profile in (app.member, auditor):
        response = app.client.post(url, headers=app.headers(profile))
        assert response.status_code == 403, (url, response.status_code)


def test_an_auditor_can_review_but_never_change_anything(app: App) -> None:
    auditor = app.profile("Ines", "auditor")
    run_id = finished_run(app, app.member)
    headers = app.headers(auditor)

    assert app.client.get(f"/api/runs/{run_id}", headers=headers).status_code == 200
    assert app.client.get("/api/settings/policy/history", headers=headers).status_code == 200
    assert app.client.post("/api/runs", json={"goal_text": GOAL}, headers=headers).status_code == 403
    assert app.client.delete(f"/api/runs/{run_id}", headers=headers).status_code == 403
    assert set_policy(app, auditor, {}).status_code == 403
    assert app.client.post("/api/memory", json={"type": "preference", "content": "Ines likes tea"},
                           headers=headers).status_code == 403
    assert count(app, "runs", "run_id = ?", (run_id,)) == 1


# ---- W08 backend: bounded, parameterised audit filters --------------------------------------------------------------

def test_audit_filters_narrow_by_type_actor_outcome_and_text(app: App) -> None:
    app.submit(app.member, "Summarise the Atlas notes")
    app.client.post("/api/runs", json={"goal_text": "Pay $10 to Sam"}, headers=app.headers(app.member))
    app.db.execute("UPDATE runs SET status = 'SUCCEEDED'")
    services_audit = AuditLog(app.db)
    services_audit.append("step.finished", actor="agent:communication", payload={"step": "S1", "status": "failed"})
    services_audit.append("step.finished", actor="agent:file_data", payload={"step": "S2", "status": "succeeded"})

    def events(query: str) -> list[dict]:
        response = app.client.get(f"/api/audit?{query}", headers=app.headers(app.admin))
        assert response.status_code == 200, response.text
        return response.json()["data"]

    assert {e["event_type"] for e in events("event_type=policy.")} == {"policy.financial_blocked"}
    assert {e["actor"] for e in events("actor=agent:")} == {"agent:communication", "agent:file_data"}
    assert [e["payload"]["step"] for e in events("outcome=FAILED")] == ["S1"]
    assert [e["event_type"] for e in events("q=financial")] == ["policy.financial_blocked"]
    assert events("q=100%25_match") == []  # LIKE wildcards in the text are matched literally
    assert app.client.get("/api/audit?event_type=x%27%20OR%201%3D1", headers=app.headers(app.admin)).status_code == 422
