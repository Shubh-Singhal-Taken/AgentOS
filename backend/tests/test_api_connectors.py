"""Integrations API: connecting and disconnecting Google, Slack and Discord. Fake services only; nothing leaves the PC."""
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from agentos.app import PROFILE_HEADER, TOKEN_HEADER, Settings, create_app
from agentos.db import Database
from agentos.services import AppServices
from agentos.tools.discord import DiscordClient
from agentos.tools.google_auth import GoogleAuth
from agentos.tools.setup import build_connectors
from agentos.tools.slack import SlackClient

TOKEN = "t" * 64
GOOD_BOT_TOKEN = "MTIz.synthetic-bot-token.abcdefghij"
GOOD_SLACK_TOKEN = "xoxb-1111-2222-synthetictoken"
NARROW_SLACK_TOKEN = "xoxb-3333-4444-synthetictoken"  # an app created without the users:read scope
SLACK_SCOPES = {f"Bearer {GOOD_SLACK_TOKEN}": "channels:read,channels:history,chat:write,users:read",
                f"Bearer {NARROW_SLACK_TOKEN}": "channels:read,channels:history,chat:write"}


class Vault:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.fail_delete = False

    def read(self, name: str) -> str | None:
        return self.values.get(name)

    def write(self, name: str, value: str) -> None:
        self.values[name] = value

    def delete(self, name: str) -> None:
        if self.fail_delete:
            raise RuntimeError("Credential Manager refused")
        self.values.pop(name, None)


def discord_api(request: httpx.Request) -> httpx.Response:
    if request.headers["authorization"] == f"Bot {GOOD_BOT_TOKEN}":
        return httpx.Response(200, json={"id": "1", "username": "AgentOS Test Bot"})
    return httpx.Response(401, json={"message": "401: Unauthorized"})


class App:
    def __init__(self) -> None:
        self.vault = Vault()
        db = Database.in_memory()
        google = GoogleAuth(db, self.vault.read, self.vault.write, self.vault.delete,
                            refresher=lambda client, token: ("access", 4_102_444_800.0),
                            sign_in=lambda client: ("refresh", "access"), account_lookup=lambda token: "me@example.com",
                            revoke=lambda token: True)
        discord = DiscordClient(lambda: self.vault.read("DISCORD_BOT_TOKEN"), transport=httpx.MockTransport(discord_api))
        self.slack_calls: list[str] = []
        slack = SlackClient(lambda: self.vault.read("SLACK_BOT_TOKEN"), transport=httpx.MockTransport(self.slack_api))
        registry, connections = build_connectors(db, self.vault.read, self.vault.write, self.vault.delete,
                                                 google_auth=google, discord_client=discord, slack_client=slack)
        services = AppServices.create(db, generator_factory=lambda: None, llm_status=lambda: {"configured": True},
                                      registry=registry, connections=connections, synchronous=True)
        self.google = google
        self.client = TestClient(create_app(Settings(token=TOKEN, port=0), services))
        self.admin = self.profile("Arjun", "admin")

    def slack_api(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.removeprefix("/api/")
        self.slack_calls.append(method)
        scopes = SLACK_SCOPES.get(request.headers["authorization"])
        if scopes is None:
            return httpx.Response(200, json={"ok": False, "error": "invalid_auth"})
        if method == "auth.revoke":
            return httpx.Response(200, json={"ok": True, "revoked": True})
        return httpx.Response(200, headers={"x-oauth-scopes": scopes}, json={
            "ok": True, "url": "https://agentos-test.slack.com/", "team": "AgentOS Test", "user": "agentos"})

    def headers(self, profile_id: str | None = None) -> dict[str, str]:
        return {TOKEN_HEADER: TOKEN, PROFILE_HEADER: profile_id or self.admin}

    def profile(self, name: str, role: str) -> str:
        acting = getattr(self, "admin", None)
        response = self.client.post("/api/profiles", json={"display_name": name, "role": role},
                                    headers={TOKEN_HEADER: TOKEN, **({PROFILE_HEADER: acting} if acting else {})})
        return response.json()["data"]["profile_id"]

    def connector(self, name: str) -> dict:
        data = self.client.get("/api/connectors", headers=self.headers()).json()["data"]
        return next(c for c in data if c["name"] == name)


@pytest.fixture()
def app() -> App:
    return App()


def test_a_member_cannot_connect_apps(app: App) -> None:
    member = app.profile("Maya", "member")

    response = app.client.post("/api/connectors/discord/token", json={"token": GOOD_BOT_TOKEN},
                               headers=app.headers(member))

    assert response.status_code == 403
    assert "DISCORD_BOT_TOKEN" not in app.vault.values


def test_a_discord_token_is_checked_saved_and_never_returned(app: App) -> None:
    response = app.client.post("/api/connectors/discord/token", json={"token": GOOD_BOT_TOKEN}, headers=app.headers())

    assert response.status_code == 200
    assert response.json()["data"]["bot"] == "AgentOS Test Bot"
    assert GOOD_BOT_TOKEN not in response.text
    assert app.vault.values["DISCORD_BOT_TOKEN"] == GOOD_BOT_TOKEN
    assert app.connector("discord")["ready"] is True
    audit = app.client.get("/api/audit", headers=app.headers()).text
    assert GOOD_BOT_TOKEN not in audit


def test_a_rejected_discord_token_is_not_saved(app: App) -> None:
    response = app.client.post("/api/connectors/discord/token", json={"token": "MTIz.wrong-token.abcdefghijkl"},
                               headers=app.headers())

    assert response.status_code == 422
    assert "DISCORD_BOT_TOKEN" not in app.vault.values


def test_discord_disconnect_removes_the_token(app: App) -> None:
    app.client.post("/api/connectors/discord/token", json={"token": GOOD_BOT_TOKEN}, headers=app.headers())

    response = app.client.post("/api/connectors/discord/disconnect", headers=app.headers())

    assert response.json()["data"]["note"] is None
    assert app.connector("discord")["ready"] is False


def test_a_slack_token_is_checked_saved_and_never_returned(app: App) -> None:
    response = app.client.post("/api/connectors/slack/token", json={"token": GOOD_SLACK_TOKEN}, headers=app.headers())

    assert response.status_code == 200
    data = response.json()["data"]
    assert (data["team"], data["bot"], data["private_channels"]) == ("AgentOS Test", "agentos", False)
    assert GOOD_SLACK_TOKEN not in response.text
    assert app.vault.values["SLACK_BOT_TOKEN"] == GOOD_SLACK_TOKEN
    slack = app.connector("slack")
    assert slack["ready"] is True and slack["detail"] == "Connected to AgentOS Test as @agentos"
    assert "Post messages (only after your approval)" in slack["scopes"]
    assert GOOD_SLACK_TOKEN not in app.client.get("/api/audit", headers=app.headers()).text


def test_a_slack_app_missing_a_permission_is_refused(app: App) -> None:
    response = app.client.post("/api/connectors/slack/token", json={"token": NARROW_SLACK_TOKEN},
                               headers=app.headers())

    assert response.status_code == 422 and "users:read" in response.json()["error"]["message"]
    assert "SLACK_BOT_TOKEN" not in app.vault.values


def test_a_user_token_is_refused_before_asking_slack(app: App) -> None:
    response = app.client.post("/api/connectors/slack/token", json={"token": "xoxp-1111-2222-synthetictoken"},
                               headers=app.headers())

    assert response.status_code == 422 and "Bot User OAuth Token" in response.json()["error"]["message"]
    assert app.slack_calls == []


def test_a_member_cannot_connect_slack(app: App) -> None:
    member = app.profile("Maya", "member")

    response = app.client.post("/api/connectors/slack/token", json={"token": GOOD_SLACK_TOKEN},
                               headers=app.headers(member))

    assert response.status_code == 403
    assert "SLACK_BOT_TOKEN" not in app.vault.values and app.slack_calls == []


def test_slack_disconnect_revokes_and_removes_the_token(app: App) -> None:
    app.client.post("/api/connectors/slack/token", json={"token": GOOD_SLACK_TOKEN}, headers=app.headers())

    response = app.client.post("/api/connectors/slack/disconnect", headers=app.headers())

    assert response.json()["data"]["note"] is None
    assert "auth.revoke" in app.slack_calls and "SLACK_BOT_TOKEN" not in app.vault.values
    slack = app.connector("slack")
    assert slack["ready"] is False and slack["detail"].startswith("Add the bot token")


def test_a_failed_token_delete_on_slack_disconnect_is_reported_and_audited(app: App) -> None:
    app.client.post("/api/connectors/slack/token", json={"token": GOOD_SLACK_TOKEN}, headers=app.headers())
    app.vault.fail_delete = True

    response = app.client.post("/api/connectors/slack/disconnect", headers=app.headers())

    assert response.status_code == 500 and "already revoked" in response.json()["error"]["message"]
    assert "connector.disconnected" in app.client.get("/api/audit", headers=app.headers()).text


def test_google_needs_a_desktop_app_client_file(app: App, tmp_path: Path) -> None:
    web_client = tmp_path / "web.json"
    web_client.write_text(json.dumps({"web": {"client_id": "x", "client_secret": "y"}}))

    refused = app.client.post("/api/connectors/google/client", json={"path": str(web_client)}, headers=app.headers())
    not_ready = app.client.post("/api/connectors/google/connect", headers=app.headers())

    assert refused.status_code == 422 and "Desktop app" in refused.json()["error"]["message"]
    assert not_ready.status_code == 409


def test_google_client_then_sign_in_then_disconnect(app: App, tmp_path: Path) -> None:
    desktop = tmp_path / "desktop.json"
    desktop.write_text(json.dumps({"installed": {"client_id": "id.apps.googleusercontent.com", "client_secret": "s"}}))

    configured = app.client.post("/api/connectors/google/client", json={"path": str(desktop)}, headers=app.headers())
    app.google.sign_in_now()  # the browser step, done synchronously by the fake sign-in

    assert configured.status_code == 200
    google = app.connector("google")
    assert google["ready"] is True and google["account"] == "me@example.com"
    assert "Read Gmail" in google["scopes"]
    member = app.profile("Maya", "member")
    as_member = next(c for c in app.client.get("/api/connectors", headers=app.headers(member)).json()["data"]
                     if c["name"] == "google")
    assert as_member["account"] is None and as_member["client_path"] is None and "me@" not in as_member["detail"]
    disconnected = app.client.post("/api/connectors/google/disconnect", headers=app.headers())
    assert disconnected.json()["data"]["note"] is None
    assert app.connector("google")["ready"] is False and "GOOGLE_OAUTH_TOKEN" not in app.vault.values
