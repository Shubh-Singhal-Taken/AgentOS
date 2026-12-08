"""What AgentOS remembers for each profile: preferences, project and team facts, run history and feedback.

Every read and write is filtered by profile, so one profile never sees another's items. Search ranks items by the
query's keywords; this module is the one place where vector search would plug in.
"""
from __future__ import annotations

import re
import sqlite3
import uuid
from struct import pack
from dataclasses import dataclass
from typing import Any, get_args

from agentos.catalog import MemoryType
from agentos.db import Database, utc_now
from agentos.embeddings import Embedder
from agentos.secret_scan import find_secret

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
    secret = find_secret(text)
    if secret:  # never stored (nor embedded): memory is recalled into prompts and shown on screen
        raise ValueError(f"This looks like a {secret}. AgentOS never keeps passwords or keys in memory; "
                         "store keys in Settings → Keys instead.")
    return text


class MemoryStore:
    def __init__(self, db: Database, *, embedder: Embedder | None = None) -> None:
        self._db = db
        self._embedder = embedder or db.embedder

    def list(self, profile_id: str, *, memory_type: str | None = None,
             limit: int = DEFAULT_LIST_LIMIT) -> list[MemoryItem]:
        sql, params = "SELECT * FROM memory_items WHERE profile_id = ?", [profile_id]
        if memory_type:
            sql += " AND type = ?"
            params.append(memory_type)
        rows = self._db.query(sql + " ORDER BY updated_at DESC LIMIT ?", (*params, limit))
        return [_from_row(r) for r in rows]

    def search(self, profile_id: str, query: str, *, memory_type: str | None = None, limit: int = 5) -> list[MemoryItem]:
        return self.search_with_mode(profile_id, query, memory_type=memory_type, limit=limit)[0]

    def _vector(self, text: str) -> bytes:
        if self._embedder is None:
            raise RuntimeError("Embedding model unavailable")
        return pack("<384f", *self._embedder.embed(text))

    def _index(self, profile_id: str, item_id: str, content: str) -> None:
        if self._embedder is None:
            return
        vector = self._vector(content)
        # A concurrent edit/delete may have happened during inference.
        self._db.execute("INSERT INTO memory_vectors(item_id,profile_id,embedding) SELECT item_id,profile_id,? "
                         "FROM memory_items WHERE item_id=? AND profile_id=? AND content=? AND NOT EXISTS "
                         "(SELECT 1 FROM memory_vectors WHERE item_id=? AND profile_id=?)",
                         (vector, item_id, profile_id, content, item_id, profile_id))

    def _try_index(self, profile_id: str, item_id: str, content: str) -> None:
        try:
            self._index(profile_id, item_id, content)
        except Exception:
            pass  # The text is authoritative. The next search can backfill the missing vector.

    def search_with_mode(self, profile_id: str, query: str, *, memory_type: str | None = None,
                         limit: int = 5) -> tuple[list[MemoryItem], str]:
        words = keywords(query)
        items = self.list(profile_id, memory_type=memory_type, limit=MAX_SCAN)
        scores: dict[str, float] = {}
        mode = "keyword"
        if items and self._embedder and query.strip():
            try:
                vector = self._vector(query)
                missing = self._db.query("SELECT m.item_id,m.content FROM memory_items m WHERE profile_id=? "
                    "AND NOT EXISTS(SELECT 1 FROM memory_vectors v WHERE v.item_id=m.item_id AND v.profile_id=?)",
                    (profile_id, profile_id))
                for row in missing:
                    self._index(profile_id, row["item_id"], row["content"])
                rows = self._db.query("SELECT item_id,1-vec_distance_cosine(embedding,?) AS similarity "
                                      "FROM memory_vectors WHERE profile_id=?", (vector, profile_id))
                scores = {r["item_id"]: r["similarity"] for r in rows if (r["similarity"] or 0) >= 0.32}
                mode = "hybrid"
            except Exception:
                pass  # Includes a removable model drive going offline. Keep lexical recall available.
        scored = [(sum(1 for w in words if w in item.content.lower()) / max(1, len(words)) + scores.get(item.item_id, 0),
                   item.updated_at, item) for item in items]
        hits = sorted((entry for entry in scored if entry[0]), key=lambda entry: (entry[0], entry[1]), reverse=True)
        return [item for _, _, item in hits[:limit]], mode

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
        self._try_index(profile_id, item_id, text)
        return MemoryItem(item_id, memory_type, text, source, now, now)

    def update(self, profile_id: str, item_id: str, memory_type: str, content: str) -> MemoryItem | None:
        """Change an item's type and text. None when the profile has no such item."""
        text = _checked(memory_type, content)
        if self.get(profile_id, item_id) is None:
            return None
        self._db.execute("UPDATE memory_items SET type = ?, content = ?, updated_at = ? WHERE item_id = ? AND "
                         "profile_id = ?", (memory_type, text, utc_now(), item_id, profile_id))
        self._try_index(profile_id, item_id, text)
        return self.get(profile_id, item_id)

    def delete(self, profile_id: str, item_id: str) -> bool:
        if self.get(profile_id, item_id) is None:
            return False
        self._db.execute("DELETE FROM memory_items WHERE item_id = ? AND profile_id = ?", (item_id, profile_id))
        return self.get(profile_id, item_id) is None
