"""Builds the tool registry: which tools have executors, and whether each connector is ready to use."""
from __future__ import annotations

import json
from collections.abc import Callable

from agentos.db import Database, utc_now
from agentos.tools.base import ConnectorState, ToolRegistry
from agentos.tools.files import SCOPE_MODES, FileScope, FileTools
from agentos.tools.memory import MemoryTools
from agentos.tools.web import KEY_NAME as TAVILY_KEY, TavilyClient, WebTools

FILE_SCOPE_KEY = "files.scope"
DEFAULT_SCOPE = FileScope(mode="user_folders")

SecretReader = Callable[[str], str | None]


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


def build_registry(db: Database, read_secret: SecretReader, file_tools: FileTools | None = None,
                   web_client: TavilyClient | None = None) -> ToolRegistry:
    registry = ToolRegistry()

    files = file_tools or FileTools(lambda: load_file_scope(db))
    registry.register("files.search", files.search)
    registry.register("files.read", files.read)
    registry.register("files.move", files.move)
    registry.register("files.delete", files.delete)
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
        "memory", True, "Keyword search (semantic search arrives in a later build)"))
    return registry
