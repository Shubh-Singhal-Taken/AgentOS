"""Memory connector: what AgentOS remembers for each profile (preferences, projects, team facts, history).

This build matches by keywords. Semantic (vector) search replaces the matching on Day 4; the tools and the stored
items stay the same. Each profile only ever sees its own items.
"""
from __future__ import annotations

import re
import uuid

from agentos.catalog import MemorySaveArgs, MemorySearchArgs
from agentos.db import Database, utc_now
from agentos.tools.base import ToolContext, ToolError, ToolResult

WORD = re.compile(r"[\w:]{3,}", re.UNICODE)
STOPWORDS = frozenset({"the", "and", "for", "with", "that", "this", "what", "when", "where", "which", "who", "does",
                       "did", "are", "was", "were", "has", "have", "how", "about", "from", "into", "our", "your",
                       "you", "can", "will", "would", "should", "like", "any", "all", "out", "get"})
MAX_SCAN = 2_000


def _keywords(text: str) -> list[str]:
    words = [w.lower() for w in WORD.findall(text)]
    return list(dict.fromkeys(w for w in words if w not in STOPWORDS))[:12]


class MemoryTools:
    def __init__(self, db: Database) -> None:
        self._db = db

    def search(self, args: MemorySearchArgs, context: ToolContext) -> ToolResult:
        sql = "SELECT item_id, type, content, source, updated_at FROM memory_items WHERE profile_id = ?"
        params: list[str | int] = [context.profile_id]
        if args.type:
            sql += " AND type = ?"
            params.append(args.type)
        rows = self._db.query(sql + " ORDER BY updated_at DESC LIMIT ?", (*params, MAX_SCAN))
        keywords = _keywords(args.query)
        scored = []
        for row in rows:
            text = row["content"].lower()
            score = sum(1 for word in keywords if word in text)
            if score:
                scored.append((score, row["updated_at"], row))
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        items = [{"item_id": r["item_id"], "type": r["type"], "content": r["content"], "source": r["source"],
                  "updated_at": r["updated_at"]} for _, _, r in scored[:args.limit]]
        return ToolResult(items, f"Found {len(items)} remembered item(s) for “{args.query}”.")

    def save(self, args: MemorySaveArgs, context: ToolContext) -> ToolResult:
        content = args.content.strip()
        existing = self._db.query_one("SELECT item_id FROM memory_items WHERE profile_id = ? AND type = ? AND content = ?",
                                      (context.profile_id, args.type, content))
        if existing is not None:
            return ToolResult({"item_id": existing["item_id"], "type": args.type, "content": content},
                              "Already remembered.", verification="An identical item was already saved.")
        item_id, now = uuid.uuid4().hex, utc_now()
        self._db.execute("INSERT INTO memory_items (item_id, profile_id, type, content, source, created_at, updated_at)"
                         " VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (item_id, context.profile_id, args.type, content, f"run:{context.run_id}", now, now))
        stored = self._db.query_one("SELECT content FROM memory_items WHERE item_id = ?", (item_id,))
        if stored is None or stored["content"] != content:
            raise ToolError("failed", "The memory item could not be read back after saving.")
        return ToolResult({"item_id": item_id, "type": args.type, "content": content},
                          f"Remembered a {args.type} item.", verification="Read back from the memory store.")
