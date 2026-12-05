"""What AgentOS remembers for each profile: preferences, project and team facts, run history and feedback.

Every read and write is filtered by profile, so one profile never sees another's items. Search ranks items by the
query's keywords; this module is the one place where vector search would plug in.
"""
from __future__ import annotations

import re
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any, get_args

from agentos.catalog import MemoryType
from agentos.db import Database, utc_now

MEMORY_TYPES: tuple[str, ...] = get_args(MemoryType)
MAX_CONTENT = 2_000
MAX_SCAN = 2_000
DEFAULT_LIST_LIMIT = 200
WORD = re.compile(r"[\w:]{3,}", re.UNICODE)
MAX_KEYWORDS = 12
STOPWORDS = frozenset({"the", "and", "for", "with", "that", "this", "what", "when", "where", "which", "who", "does",
                       "did", "are", "was", "were", "has", "have", "how", "about", "from", "into", "our", "your",
                       "you", "can", "will", "would", "should", "like", "any", "all", "out", "get"})


def keywords(text: str) -> list[str]:
    words = [w.lower() for w in WORD.findall(text)]
    return list(dict.fromkeys(w for w in words if w not in STOPWORDS))[:MAX_KEYWORDS]


@dataclass(frozen=True)
class MemoryItem:
    item_id: str
    type: str
    content: str
    source: str | None
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {"item_id": self.item_id, "type": self.type, "content": self.content, "source": self.source,
                "created_at": self.created_at, "updated_at": self.updated_at}


def _from_row(row: sqlite3.Row) -> MemoryItem:
    return MemoryItem(row["item_id"], row["type"], row["content"], row["source"], row["created_at"],
                      row["updated_at"])


def _checked(memory_type: str, content: str) -> str:
    if memory_type not in MEMORY_TYPES:
        raise ValueError(f"The type must be one of: {', '.join(MEMORY_TYPES)}.")
    text = content.strip()
    if not 1 <= len(text) <= MAX_CONTENT:
        raise ValueError(f"A memory item must be 1 to {MAX_CONTENT} characters.")
    return text


class MemoryStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def list(self, profile_id: str, *, memory_type: str | None = None,
             limit: int = DEFAULT_LIST_LIMIT) -> list[MemoryItem]:
        sql, params = "SELECT * FROM memory_items WHERE profile_id = ?", [profile_id]
        if memory_type:
            sql += " AND type = ?"
            params.append(memory_type)
        rows = self._db.query(sql + " ORDER BY updated_at DESC LIMIT ?", (*params, limit))
        return [_from_row(r) for r in rows]

    def search(self, profile_id: str, query: str, *, memory_type: str | None = None, limit: int = 5) -> list[MemoryItem]:
        """Items sharing the most keywords with the query, most recently updated first among equals."""
        words = keywords(query)
        if not words:
            return []
        scored = [(sum(1 for w in words if w in item.content.lower()), item.updated_at, item)
                  for item in self.list(profile_id, memory_type=memory_type, limit=MAX_SCAN)]
        hits = sorted((entry for entry in scored if entry[0]), key=lambda entry: (entry[0], entry[1]), reverse=True)
        return [item for _, _, item in hits[:limit]]

    def get(self, profile_id: str, item_id: str) -> MemoryItem | None:
        row = self._db.query_one("SELECT * FROM memory_items WHERE item_id = ? AND profile_id = ?",
                                 (item_id, profile_id))
        return _from_row(row) if row else None

    def find_same(self, profile_id: str, memory_type: str, content: str) -> MemoryItem | None:
        row = self._db.query_one("SELECT * FROM memory_items WHERE profile_id = ? AND type = ? AND content = ?",
                                 (profile_id, memory_type, content.strip()))
        return _from_row(row) if row else None

    def create(self, profile_id: str, memory_type: str, content: str, source: str) -> MemoryItem:
        text = _checked(memory_type, content)
        item_id, now = uuid.uuid4().hex, utc_now()
        self._db.execute("INSERT INTO memory_items (item_id, profile_id, type, content, source, created_at, updated_at)"
                         " VALUES (?, ?, ?, ?, ?, ?, ?)", (item_id, profile_id, memory_type, text, source, now, now))
        return MemoryItem(item_id, memory_type, text, source, now, now)

    def update(self, profile_id: str, item_id: str, memory_type: str, content: str) -> MemoryItem | None:
        """Change an item's type and text. None when the profile has no such item."""
        text = _checked(memory_type, content)
        if self.get(profile_id, item_id) is None:
            return None
        self._db.execute("UPDATE memory_items SET type = ?, content = ?, updated_at = ? WHERE item_id = ? AND "
                         "profile_id = ?", (memory_type, text, utc_now(), item_id, profile_id))
        return self.get(profile_id, item_id)

    def delete(self, profile_id: str, item_id: str) -> bool:
        if self.get(profile_id, item_id) is None:
            return False
        self._db.execute("DELETE FROM memory_items WHERE item_id = ? AND profile_id = ?", (item_id, profile_id))
        return self.get(profile_id, item_id) is None
