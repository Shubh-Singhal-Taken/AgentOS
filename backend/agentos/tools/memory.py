"""Memory connector: the tools agents use to recall and save what AgentOS remembers for the profile running the plan
(preferences, projects, team facts, history). Storage and matching live in agentos/memory_store.py; each profile only
ever sees its own items.
"""
from __future__ import annotations

from agentos.catalog import MemorySaveArgs, MemorySearchArgs
from agentos.db import Database
from agentos.memory_store import SUGGESTED, MemoryStore
from agentos.tools.base import ToolContext, ToolError, ToolResult


class MemoryTools:
    def __init__(self, db: Database) -> None:
        self._store = MemoryStore(db)

    def search(self, args: MemorySearchArgs, context: ToolContext) -> ToolResult:
        found, mode = self._store.search_with_mode(context.profile_id, args.query, memory_type=args.type, limit=args.limit)
        items = [{"item_id": i.item_id, "type": i.type, "content": i.content, "source": i.source,
                  "updated_at": i.updated_at} for i in found]
        return ToolResult(items, f"Found {len(items)} remembered item(s) using {mode} search.")

    def save(self, args: MemorySaveArgs, context: ToolContext) -> ToolResult:
        content = args.content.strip()
        try:
            existing = self._store.find_similar(context.profile_id, args.type, content)
        except ValueError as exc:
            raise ToolError("validation", str(exc)) from exc
        if existing is not None:
            return ToolResult({"item_id": existing.item_id, "type": existing.type, "content": existing.content},
                              "Already remembered.", verification="An item saying the same thing was already saved.")
        try:  # an agent's memory waits for the person to confirm it before planning may recall it
            item = self._store.create(context.profile_id, args.type, content, f"run:{context.run_id}",
                                      status=SUGGESTED)
        except ValueError as exc:
            raise ToolError("validation", str(exc)) from exc
        stored = self._store.get(context.profile_id, item.item_id)
        if stored is None or stored.content != content:
            raise ToolError("failed", "The memory item could not be read back after saving.")
        return ToolResult({"item_id": item.item_id, "type": args.type, "content": content},
                          f"Suggested a {args.type} item to remember; it is used once you confirm it in Memory.",
                          verification="Read back from the memory store (waiting for confirmation).")
