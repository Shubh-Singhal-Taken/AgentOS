"""Builds the tool registry (which tools have executors and whether each connector is ready) and the controls the
Integrations screen uses to connect and disconnect apps."""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from agentos.credentials import delete_secret as keyring_delete
from agentos.credentials import secret_source as keyring_source
from agentos.credentials import set_secret as keyring_set
from agentos.db import Database, utc_now
from agentos.tools.base import ConnectorState, ToolRegistry
from agentos.tools.discord import KEY_NAME as DISCORD_KEY
from agentos.tools.discord import DiscordClient, DiscordTools
from agentos.tools.files import SCOPE_MODES, FileScope, FileTools
from agentos.tools.github import CLIENT_ID_KEY as GITHUB_CLIENT_ID_KEY
from agentos.tools.github import KEY_NAME as GITHUB_KEY
from agentos.tools.github import DeviceSignIn, GitHubClient, GitHubTools
from agentos.tools.google import CalendarTools, GmailTools, GoogleApi
from agentos.tools.google_auth import GoogleAuth
from agentos.tools.memory import MemoryTools
from agentos.tools.slack import KEY_NAME as SLACK_KEY
from agentos.tools.slack import SlackClient, SlackTools, remembered_workspace
from agentos.tools.web import KEY_NAME as TAVILY_KEY, TavilyClient, WebTools

FILE_SCOPE_KEY = "files.scope"
DEFAULT_SCOPE = FileScope(mode="user_folders")

SecretReader = Callable[[str], str | None]
SecretWriter = Callable[[str, str], None]
SecretDeleter = Callable[[str], None]
SecretSource = Callable[[str], str | None]


@dataclass(frozen=True)
class Connections:
    """What the Integrations and Settings APIs need to connect apps and manage keys. Secrets go straight to Windows
    Credential Manager and are never returned; secret_source only says where one comes from ("stored" or "env")."""
    google: GoogleAuth
    slack: SlackClient
    discord: DiscordClient
    read_secret: SecretReader
    write_secret: SecretWriter
    delete_secret: SecretDeleter
    secret_source: SecretSource = keyring_source
    github: GitHubClient | None = None
    github_sign_in: DeviceSignIn | None = None


def load_file_scope(db: Database) -> FileScope:
    row = db.query_one("SELECT value_json FROM settings WHERE key = ?", (FILE_SCOPE_KEY,))
    if row is None:
        return DEFAULT_SCOPE
    value = json.loads(row["value_json"])
    mode = value.get("mode") if value.get("mode") in SCOPE_MODES else DEFAULT_SCOPE.mode
    return FileScope(mode=mode, folders=tuple(str(f) for f in value.get("folders", [])))


def save_file_scope(db: Database, scope: FileScope) -> None:
    db.execute(
        "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (FILE_SCOPE_KEY, json.dumps(scope.to_dict()), utc_now()),
    )


def _register_local(registry: ToolRegistry, db: Database, read_secret: SecretReader, file_tools: FileTools | None,
                    web_client: TavilyClient | None) -> None:
    files = file_tools or FileTools(lambda: load_file_scope(db))
    for name in ("search", "read", "move", "delete"):
        registry.register(f"files.{name}", getattr(files, name))
    registry.register_recovery("files.move", files.recover_move)
    registry.register_recovery("files.delete", files.recover_delete)
    registry.register_connector("files", lambda: ConnectorState(
        "files", True, f"Scope: {load_file_scope(db).mode.replace('_', ' ')}"))

    client = web_client or TavilyClient(lambda: read_secret(TAVILY_KEY))
    web = WebTools(client)
    registry.register("web.search", web.search)
    registry.register("web.fetch", web.fetch)
    registry.register_connector("web", lambda: ConnectorState(
        "web", client.ready(), "Tavily key set" if client.ready() else f"Add {TAVILY_KEY} to connect"))

    memory = MemoryTools(db)
    registry.register("memory.search", memory.search)
    registry.register("memory.save", memory.save)
    registry.register_connector("memory", lambda: ConnectorState(
        "memory", True, "Profile memory with local semantic search when the embedding model is available."))


def _register_google(registry: ToolRegistry, google: GoogleAuth, transport: httpx.BaseTransport | None) -> None:
    api = GoogleApi(google.access_token, on_unauthorized=google.forget_access_token, transport=transport)
    gmail, calendar = GmailTools(api), CalendarTools(api)
    for name in ("search", "read", "draft", "send"):
        registry.register(f"gmail.{name}", getattr(gmail, name))
    registry.register("calendar.freebusy", calendar.freebusy)
    registry.register("calendar.create_event", calendar.create_event)
    registry.register_recovery("gmail.send", gmail.recover_send)
    registry.register_recovery("calendar.create_event", calendar.recover_event)
    registry.register_connector("google", google.state)


def _slack_state(slack: SlackClient, db: Database) -> ConnectorState:
    status, reason = slack.token_state()
    if status == "missing":
        return ConnectorState("slack", False, "Add the bot token (api.slack.com/apps → OAuth & Permissions) to connect")
    if status == "rejected":
        return ConnectorState("slack", False, f"Slack rejected the saved token ({reason}). Paste a new one to reconnect.")
    workspace = remembered_workspace(db)
    detail = f"Connected to {workspace['team']} as @{workspace['bot']}" if workspace else "Bot token set"
    return ConnectorState("slack", True, detail)


def _register_slack(registry: ToolRegistry, slack: SlackClient, db: Database) -> None:
    tools = SlackTools(slack)
    registry.register("slack.list_channels", tools.list_channels)
    registry.register("slack.read_channel_history", tools.read_channel_history)
    registry.register("slack.post_message", tools.post_message)
    registry.register_recovery("slack.post_message", tools.recover_post)
    registry.register_connector("slack", lambda: _slack_state(slack, db))


def _register_discord(registry: ToolRegistry, discord: DiscordClient) -> None:
    tools = DiscordTools(discord)
    registry.register("discord.read_channel", tools.read_channel)
    registry.register("discord.post_message", tools.post_message)
    registry.register_recovery("discord.post_message", tools.recover_post)
    registry.register_connector("discord", lambda: ConnectorState(
        "discord", discord.ready(),
        "Bot token set" if discord.ready() else "Add the bot token (Developer Portal → Bot) to connect"))


def _github_state(github: GitHubClient, sign_in: DeviceSignIn) -> ConnectorState:
    if github.ready():
        return ConnectorState("github", True, "Signed in (public repositories)")
    status = sign_in.status()
    if status["waiting"]:
        return ConnectorState("github", False, "Waiting for GitHub device sign-in.")
    if status["error"]:
        return ConnectorState("github", False, f"Sign-in did not finish: {status['error']}")
    if not sign_in.configured():
        return ConnectorState("github", False, f"Add {GITHUB_CLIENT_ID_KEY} in Settings → Keys, then sign in")
    return ConnectorState("github", False, "Sign in to GitHub to connect")


def _register_github(registry: ToolRegistry, github: GitHubClient, sign_in: DeviceSignIn) -> None:
    tools = GitHubTools(github)
    registry.register("github.list_issues", tools.list_issues)
    registry.register("github.list_pull_requests", tools.list_pull_requests)
    registry.register("github.create_issue", tools.create_issue)
    registry.register_recovery("github.create_issue", tools.recover_issue)
    registry.register_connector("github", lambda: _github_state(github, sign_in))


def build_connectors(db: Database, read_secret: SecretReader, write_secret: SecretWriter = keyring_set,
                     delete_secret: SecretDeleter = keyring_delete, *, file_tools: FileTools | None = None,
                     web_client: TavilyClient | None = None, google_auth: GoogleAuth | None = None,
                     discord_client: DiscordClient | None = None, slack_client: SlackClient | None = None,
                     google_transport: httpx.BaseTransport | None = None,
                     secret_source: SecretSource = keyring_source, github_client: GitHubClient | None = None,
                     github_sign_in: DeviceSignIn | None = None) -> tuple[ToolRegistry, Connections]:
    registry = ToolRegistry()
    _register_local(registry, db, read_secret, file_tools, web_client)
    google = google_auth or GoogleAuth(db, read_secret, write_secret, delete_secret)
    _register_google(registry, google, google_transport)
    slack = slack_client or SlackClient(lambda: read_secret(SLACK_KEY))
    _register_slack(registry, slack, db)
    discord = discord_client or DiscordClient(lambda: read_secret(DISCORD_KEY))
    _register_discord(registry, discord)
    github = github_client or GitHubClient(lambda: read_secret(GITHUB_KEY))
    sign_in = github_sign_in or DeviceSignIn(lambda: read_secret(GITHUB_CLIENT_ID_KEY),
                                             lambda token: write_secret(GITHUB_KEY, token))
    _register_github(registry, github, sign_in)
    return registry, Connections(google=google, slack=slack, discord=discord, read_secret=read_secret,
                                 write_secret=write_secret, delete_secret=delete_secret, secret_source=secret_source,
                                 github=github, github_sign_in=sign_in)


def build_registry(db: Database, read_secret: SecretReader, file_tools: FileTools | None = None,
                   web_client: TavilyClient | None = None) -> ToolRegistry:
    return build_connectors(db, read_secret, file_tools=file_tools, web_client=web_client)[0]
