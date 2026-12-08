"""Settings & Governance API: keys, AI model, file scope, risk policy and roles. A fake key vault stands in for Windows
Credential Manager; nothing real is read or written."""
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentos.app import PROFILE_HEADER, TOKEN_HEADER, Settings, create_app
from agentos.db import Database
from agentos.services import AppServices
from agentos.settings_store import load_llm_settings, load_policy
from agentos.tools.setup import build_connectors, load_file_scope

TOKEN = "t" * 64
SYNTHETIC_KEY = "tvly-synthetic-test-key-0001"


class Vault:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.env: dict[str, str] = {}

    def read(self, name: str) -> str | None:
        return self.values.get(name) or self.env.get(name)

    def write(self, name: str, value: str) -> None:
        self.values[name] = value

    def delete(self, name: str) -> None:
        self.values.pop(name, None)

    def source(self, name: str) -> str | None:
        return "stored" if name in self.values else "env" if name in self.env else None


class App:
    def __init__(self) -> None:
        self.vault = Vault()
        self.db = Database.in_memory()
        registry, connections = build_connectors(self.db, self.vault.read, self.vault.write, self.vault.delete,
                                                 secret_source=self.vault.source)
        self.services = AppServices.create(self.db, generator_factory=lambda: None,
                                           llm_status=lambda: {"configured": True, "problem": None},
                                           registry=registry, connections=connections, synchronous=True)
        self.client = TestClient(create_app(Settings(token=TOKEN, port=0), self.services))
        self.admin = self.profile("Arjun", "admin")

    def profile(self, name: str, role: str) -> str:
        acting = getattr(self, "admin", None)
        response = self.client.post("/api/profiles", json={"display_name": name, "role": role},
                                    headers={TOKEN_HEADER: TOKEN, **({PROFILE_HEADER: acting} if acting else {})})
        return response.json()["data"]["profile_id"]

    def headers(self, profile_id: str | None = None) -> dict[str, str]:
        return {TOKEN_HEADER: TOKEN, PROFILE_HEADER: profile_id or self.admin}

    def post(self, path: str, body: dict | None = None, profile_id: str | None = None):
        return self.client.post(path, json=body, headers=self.headers(profile_id))

    def settings(self, profile_id: str | None = None) -> dict:
        return self.client.get("/api/settings", headers=self.headers(profile_id)).json()["data"]

    def audit_text(self) -> str:
        return self.client.get("/api/audit", headers=self.headers()).text


@pytest.fixture()
def app() -> App:
    return App()


def test_everyone_can_look_but_only_an_admin_can_change_settings(app: App) -> None:
    member = app.profile("Maya", "member")

    viewed = app.settings(member)
    refused = app.post("/api/settings/policy", {"overrides": {}, "approval_expiry_minutes": 15}, member)

    assert viewed["can_edit"] is False and app.settings()["can_edit"] is True
    assert refused.status_code == 403


def test_checklist_counts_an_explicit_choice_even_when_it_matches_the_default(app: App) -> None:
    assert app.settings()["file_scope_chosen"] is False
    assert app.settings()["has_started_run"] is False
    response = app.post("/api/settings/file-scope", {"mode": "user_folders", "folders": []})
    assert response.json()["data"]["settings"]["file_scope_chosen"] is True


def test_a_key_is_stored_in_the_vault_and_never_returned_or_audited(app: App) -> None:
    response = app.post("/api/settings/keys/TAVILY_API_KEY", {"value": SYNTHETIC_KEY})

    assert response.status_code == 200
    assert app.vault.values["TAVILY_API_KEY"] == SYNTHETIC_KEY
    assert SYNTHETIC_KEY not in response.text and SYNTHETIC_KEY not in app.audit_text()
    keys = {k["name"]: k["source"] for k in response.json()["data"]["settings"]["keys"]}
    assert keys["TAVILY_API_KEY"] == "stored" and keys["GROQ_API_KEY"] is None


def test_only_the_keys_listed_in_settings_can_be_written(app: App) -> None:
    response = app.post("/api/settings/keys/SLACK_BOT_TOKEN", {"value": "xoxb-1111-2222-synthetictoken"})

    assert response.status_code == 404 and app.vault.values == {}


def test_a_member_cannot_store_a_key(app: App) -> None:
    member = app.profile("Maya", "member")

    response = app.post("/api/settings/keys/TAVILY_API_KEY", {"value": SYNTHETIC_KEY}, member)

    assert response.status_code == 403 and app.vault.values == {}


def test_removing_a_key_says_when_backend_env_still_sets_it(app: App) -> None:
    app.vault.env["GROQ_API_KEY"] = "gsk-synthetic"
    app.post("/api/settings/keys/GROQ_API_KEY", {"value": "gsk-synthetic-stored"})

    response = app.client.delete("/api/settings/keys/GROQ_API_KEY", headers=app.headers())

    assert "GROQ_API_KEY" not in app.vault.values
    assert "backend/.env" in response.json()["data"]["note"]


def test_a_raised_tier_applies_at_once_and_survives_a_restart(app: App) -> None:
    response = app.post("/api/settings/policy", {"overrides": {"files.move": "high_impact"},
                                                 "approval_expiry_minutes": 20})

    assert response.status_code == 200
    tools = {t["name"]: t["risk"] for t in app.client.get("/api/tools", headers=app.headers()).json()["data"]}
    assert tools["files.move"] == "high_impact"
    assert app.services.approvals.expiry == timedelta(minutes=20)
    saved = load_policy(app.db)
    assert saved.overrides == (("files.move", "high_impact"),) and saved.approval_expiry_minutes == 20


@pytest.mark.parametrize("body", [
    {"overrides": {"gmail.send": "read"}, "approval_expiry_minutes": 15},  # lowering is never allowed
    {"overrides": {"nope.tool": "high_impact"}, "approval_expiry_minutes": 15},
    {"overrides": {"files.move": "very_high"}, "approval_expiry_minutes": 15},
    {"overrides": {}, "approval_expiry_minutes": 2},
])
def test_an_unsafe_or_invalid_policy_is_refused(app: App, body: dict) -> None:
    response = app.post("/api/settings/policy", body)

    assert response.status_code == 422
    assert load_policy(app.db).overrides == ()


def test_the_ai_model_choice_is_checked_saved_and_can_be_reset(app: App) -> None:
    insecure = app.post("/api/settings/llm", {"provider": "openai_compatible", "model": "deepseek/v4",
                                              "base_url": "http://models.example.com/v1"})
    with_password = app.post("/api/settings/llm", {"provider": "openai_compatible", "model": "deepseek/v4",
                                                   "base_url": "https://user:pw@models.example.com/v1"})
    saved = app.post("/api/settings/llm", {"provider": "openai_compatible", "model": "deepseek/v4",
                                           "base_url": "https://models.example.com/v1/"})

    assert insecure.status_code == 422 and with_password.status_code == 422
    assert saved.status_code == 200
    settings = load_llm_settings(app.db)
    assert (settings.provider, settings.model, settings.base_url) == ("openai_compatible", "deepseek/v4",
                                                                      "https://models.example.com/v1")
    reset = app.post("/api/settings/llm/reset")
    assert reset.json()["data"]["settings"]["llm"]["saved"] is None


def test_a_new_endpoint_host_never_receives_the_old_endpoints_key(app: App) -> None:
    first = {"provider": "openai_compatible", "model": "deepseek/v4", "base_url": "https://models.example.com/v1"}
    app.post("/api/settings/llm", first)
    app.post("/api/settings/keys/AGENTOS_LLM_API_KEY", {"value": "sk-synthetic-endpoint-key"})

    same_host = app.post("/api/settings/llm", {**first, "model": "deepseek/v5"})
    moved = app.post("/api/settings/llm", {**first, "base_url": "https://other.example.net/v1"})

    assert same_host.json()["data"]["note"] is None
    assert "AGENTOS_LLM_API_KEY" not in app.vault.values  # removed: it belonged to models.example.com
    assert "Paste that endpoint's key" in moved.json()["data"]["note"]
    assert "other.example.net" in app.audit_text() and "/v1" not in app.audit_text()


def test_an_endpoint_change_is_refused_while_backend_env_holds_the_key(app: App) -> None:
    app.vault.env["AGENTOS_LLM_API_KEY"] = "sk-synthetic-env-key"

    moved = app.post("/api/settings/llm", {"provider": "openai_compatible", "model": "m",
                                           "base_url": "https://b.example.com"})
    link_local = app.post("/api/settings/llm", {"provider": "openai_compatible", "model": "m",
                                                "base_url": "https://169.254.169.254/v1"})

    assert moved.status_code == 409 and "backend/.env" in moved.json()["error"]["message"]
    assert link_local.status_code == 422


def test_file_scope_accepts_real_folders_only(app: App, tmp_path: Path) -> None:
    folder = tmp_path / "Atlas"
    folder.mkdir()
    (folder / "notes.md").write_text("synthetic", encoding="utf-8")

    missing = app.post("/api/settings/file-scope", {"mode": "selected_folders", "folders": [str(tmp_path / "nope")]})
    a_file = app.post("/api/settings/file-scope", {"mode": "selected_folders", "folders": [str(folder / "notes.md")]})
    empty = app.post("/api/settings/file-scope", {"mode": "selected_folders", "folders": []})
    drive = app.post("/api/settings/file-scope", {"mode": "selected_folders", "folders": [tmp_path.anchor]})
    saved = app.post("/api/settings/file-scope", {"mode": "selected_folders", "folders": [str(folder), str(folder)]})

    assert [r.status_code for r in (missing, a_file, empty, drive)] == [422, 422, 422, 422]
    assert saved.status_code == 200
    assert load_file_scope(app.db).folders == (str(folder.resolve()),)


def test_roles_can_change_but_the_last_admin_always_stays(app: App) -> None:
    member = app.profile("Maya", "member")

    last_admin = app.post(f"/api/profiles/{app.admin}/role", {"role": "member"})
    promoted = app.post(f"/api/profiles/{member}/role", {"role": "admin"})
    demoted = app.post(f"/api/profiles/{app.admin}/role", {"role": "auditor"}, member)

    assert last_admin.status_code == 409
    assert promoted.status_code == 200 and demoted.status_code == 200
    roles = {p["profile_id"]: p["role"] for p in demoted.json()["data"]}
    assert roles == {app.admin: "auditor", member: "admin"}
    assert "profile.role_changed" in app.client.get("/api/audit", headers=app.headers(member)).text
