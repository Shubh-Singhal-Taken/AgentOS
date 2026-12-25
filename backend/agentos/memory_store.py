"""What AgentOS remembers for each profile: preferences, project and team facts, run history and feedback.

Every read and write is filtered by profile, so one profile never sees another's items. Search combines keyword overlap
with local vector similarity when the embedding model is available, and falls back to keywords alone.

W06 lifecycle: items written by an agent wait as 'suggested' until the person confirms them; only 'active' items are
searched and recalled into planning. Near-duplicates are refused, every edit keeps the previous version (restorable),
and the items each run's planning used are recorded. Secrets are never stored.
"""
from __future__ import annotations

import re
import sqlite3
import uuid
from dataclasses import dataclass
from struct import pack
from typing import Any, get_args

from agentos.catalog import MemoryType
from agentos.db import Database, utc_now
from agentos.embeddings import Embedder
from agentos.secret_scan import find_secret
from agentos.similarity import jaccard, normalise

MEMORY_TYPES: tuple[str, ...] = get_args(MemoryType)
ACTIVE, SUGGESTED = "active", "suggested"
STATUSES = (ACTIVE, SUGGESTED)
MAX_CONTENT = 2_000
MAX_SCAN = 2_000
DEFAULT_LIST_LIMIT = 200
MAX_VERSIONS_SHOWN = 50
DUPLICATE_SIMILARITY = 0.92  # cosine similarity above which two items say the same thing
DUPLICATE_OVERLAP = 0.85  # keyword overlap used when the embedding model is unavailable
MIN_DUPLICATE_WORDS = 3
RECALL_SIMILARITY = 0.32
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
    status: str = ACTIVE

    def to_dict(self) -> dict[str, Any]:
        return {"item_id": self.item_id, "type": self.type, "content": self.content, "source": self.source,
                "created_at": self.created_at, "updated_at": self.updated_at, "status": self.status}


@dataclass(frozen=True)
class MemoryVersion:
    version_id: str
    type: str
    content: str
    change: str
    saved_at: str

    def to_dict(self) -> dict[str, Any]:
        return {"version_id": self.version_id, "type": self.type, "content": self.content, "change": self.change,
                "saved_at": self.saved_at}


def _from_row(row: sqlite3.Row) -> MemoryItem:
    status = row["status"] if "status" in row.keys() else ACTIVE
    return MemoryItem(row["item_id"], row["type"], row["content"], row["source"], row["created_at"],
                      row["updated_at"], status)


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

    # ---- reading ----------------------------------------------------------------------------------------------

    def list(self, profile_id: str, *, memory_type: str | None = None, limit: int = DEFAULT_LIST_LIMIT,
             status: str = ACTIVE) -> list[MemoryItem]:
        sql, params = "SELECT * FROM memory_items WHERE profile_id = ? AND status = ?", [profile_id, status]
        if memory_type:
            sql += " AND type = ?"
            params.append(memory_type)
        rows = self._db.query(sql + " ORDER BY updated_at DESC LIMIT ?", (*params, limit))
        return [_from_row(r) for r in rows]

    def get(self, profile_id: str, item_id: str) -> MemoryItem | None:
        row = self._db.query_one("SELECT * FROM memory_items WHERE item_id = ? AND profile_id = ?",
                                 (item_id, profile_id))
        return _from_row(row) if row else None

    def search(self, profile_id: str, query: str, *, memory_type: str | None = None, limit: int = 5) -> list[MemoryItem]:
        return self.search_with_mode(profile_id, query, memory_type=memory_type, limit=limit)[0]

    def search_with_mode(self, profile_id: str, query: str, *, memory_type: str | None = None,
                         limit: int = 5) -> tuple[list[MemoryItem], str]:
        """Active items only: a suggestion is never searched or recalled until the person confirms it."""
        words = keywords(query)
        items = self.list(profile_id, memory_type=memory_type, limit=MAX_SCAN)
        scores: dict[str, float] = {}
        mode = "keyword"
        if items and self._embedder and query.strip():
            try:
                scores = self._similarities(profile_id, query, RECALL_SIMILARITY)
                mode = "hybrid"
            except Exception:
                pass  # Includes a removable model drive going offline. Keep lexical recall available.
        scored = [(sum(1 for w in words if w in item.content.lower()) / max(1, len(words)) + scores.get(item.item_id, 0),
                   item.updated_at, item) for item in items]
        hits = sorted((entry for entry in scored if entry[0]), key=lambda entry: (entry[0], entry[1]), reverse=True)
        return [item for _, _, item in hits[:limit]], mode

    def find_same(self, profile_id: str, memory_type: str, content: str) -> MemoryItem | None:
        row = self._db.query_one("SELECT * FROM memory_items WHERE profile_id = ? AND type = ? AND content = ?",
                                 (profile_id, memory_type, content.strip()))
        return _from_row(row) if row else None

    def find_similar(self, profile_id: str, memory_type: str, content: str) -> MemoryItem | None:
        """An existing item of this profile and type (active or suggested) that says the same thing: the same text
        ignoring case and spacing, a very close vector, or (without the model) nearly the same words."""
        text = content.strip()
        if find_secret(text):
            return None  # never embedded or compared: saving it is refused anyway
        candidates = (self.list(profile_id, memory_type=memory_type, limit=MAX_SCAN)
                      + self.list(profile_id, memory_type=memory_type, limit=MAX_SCAN, status=SUGGESTED))
        wanted = normalise(text)
        for item in candidates:
            if normalise(item.content) == wanted:
                return item
        if self._embedder is not None:
            try:
                scores = self._similarities(profile_id, text, DUPLICATE_SIMILARITY, include_suggested=True)
                return max((c for c in candidates if c.item_id in scores), key=lambda c: scores[c.item_id],
                           default=None)
            except Exception:
                pass  # fall back to keyword overlap below
        if len(keywords(text)) < MIN_DUPLICATE_WORDS:
            return None
        return next((c for c in candidates if jaccard(c.content, text) >= DUPLICATE_OVERLAP), None)

    def history(self, profile_id: str, item_id: str) -> list[MemoryVersion]:
        rows = self._db.query("SELECT * FROM memory_versions WHERE profile_id = ? AND item_id = ? "
                              "ORDER BY saved_at DESC, rowid DESC LIMIT ?", (profile_id, item_id, MAX_VERSIONS_SHOWN))
        return [MemoryVersion(r["version_id"], r["type"], r["content"], r["change"], r["saved_at"]) for r in rows]

    def usage(self, profile_id: str, item_id: str) -> list[dict[str, str]]:
        """The runs whose planning used this item, newest first."""
        rows = self._db.query("SELECT u.run_id, u.used_at, r.goal_text, r.status FROM memory_usage u "
                              "LEFT JOIN runs r ON r.run_id = u.run_id AND r.profile_id = u.profile_id "
                              "WHERE u.profile_id = ? AND u.item_id = ? ORDER BY u.used_at DESC LIMIT 100",
                              (profile_id, item_id))
        return [{"run_id": r["run_id"], "used_at": r["used_at"], "goal_text": r["goal_text"] or "",
                 "status": r["status"] or ""} for r in rows]

    def used_in_run(self, profile_id: str, run_id: str) -> list[dict[str, Any]]:
        rows = self._db.query("SELECT u.item_id, m.type, m.content FROM memory_usage u LEFT JOIN memory_items m "
                              "ON m.item_id = u.item_id AND m.profile_id = u.profile_id WHERE u.profile_id = ? "
                              "AND u.run_id = ? ORDER BY u.used_at", (profile_id, run_id))
        return [{"item_id": r["item_id"], "type": r["type"] or "", "content": r["content"] or "",
                 "forgotten": r["content"] is None} for r in rows]

    # ---- writing ----------------------------------------------------------------------------------------------

    def create(self, profile_id: str, memory_type: str, content: str, source: str, *,
               status: str = ACTIVE) -> MemoryItem:
        text = _checked(memory_type, content)
        if status not in STATUSES:
            raise ValueError(f"Unknown memory status {status}.")
        item_id, now = uuid.uuid4().hex, utc_now()
        self._db.execute("INSERT INTO memory_items (item_id, profile_id, type, content, source, created_at, updated_at,"
                         " status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (item_id, profile_id, memory_type, text, source, now, now, status))
        self._try_index(profile_id, item_id, text)
        return MemoryItem(item_id, memory_type, text, source, now, now, status)

    def update(self, profile_id: str, item_id: str, memory_type: str, content: str, *,
               change: str = "updated") -> MemoryItem | None:
        """Change an item's type and text, keeping the previous version. None when the profile has no such item."""
        text = _checked(memory_type, content)
        with self._db.transaction():
            current = self.get(profile_id, item_id)
            if current is None:
                return None
            if current.type == memory_type and current.content == text:
                return current
            self._db.execute("INSERT INTO memory_versions (version_id, item_id, profile_id, type, content, change,"
                             " saved_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (uuid.uuid4().hex, item_id, profile_id, current.type, current.content, change, utc_now()))
            self._db.execute("UPDATE memory_items SET type = ?, content = ?, updated_at = ? WHERE item_id = ? AND "
                             "profile_id = ?", (memory_type, text, utc_now(), item_id, profile_id))
        self._try_index(profile_id, item_id, text)
        return self.get(profile_id, item_id)

    def restore(self, profile_id: str, item_id: str, version_id: str) -> MemoryItem | None:
        """Bring back an earlier version; the current text becomes a version too, so a restore can be undone."""
        row = self._db.query_one("SELECT * FROM memory_versions WHERE version_id = ? AND item_id = ? AND profile_id = ?",
                                 (version_id, item_id, profile_id))
        if row is None:
            return None
        return self.update(profile_id, item_id, row["type"], row["content"], change="restored")

    def confirm(self, profile_id: str, item_id: str) -> MemoryItem | None:
        """Turn a suggestion into an active item that planning may recall. None when it is not a suggestion."""
        with self._db.transaction():
            item = self.get(profile_id, item_id)
            if item is None or item.status != SUGGESTED:
                return None
            self._db.execute("UPDATE memory_items SET status = ?, updated_at = ? WHERE item_id = ? AND profile_id = ?",
                             (ACTIVE, utc_now(), item_id, profile_id))
        return self.get(profile_id, item_id)

    def delete(self, profile_id: str, item_id: str) -> bool:
        """Forget an item: its vector and its version history go with it (database triggers)."""
        if self.get(profile_id, item_id) is None:
            return False
        self._db.execute("DELETE FROM memory_items WHERE item_id = ? AND profile_id = ?", (item_id, profile_id))
        return self.get(profile_id, item_id) is None

    def record_usage(self, profile_id: str, run_id: str, item_ids: list[str]) -> None:
        """Remember which items planning used for a run (only items this profile owns)."""
        now = utc_now()
        for item_id in item_ids:
            self._db.execute("INSERT OR IGNORE INTO memory_usage (run_id, item_id, profile_id, used_at) SELECT ?, "
                             "item_id, profile_id, ? FROM memory_items WHERE item_id = ? AND profile_id = ?",
                             (run_id, now, item_id, profile_id))

    # ---- vectors ----------------------------------------------------------------------------------------------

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

    def _similarities(self, profile_id: str, text: str, threshold: float, *,
                      include_suggested: bool = False) -> dict[str, float]:
        vector = self._vector(text)
        missing = self._db.query("SELECT m.item_id,m.content FROM memory_items m WHERE profile_id=? "
                                 "AND NOT EXISTS(SELECT 1 FROM memory_vectors v WHERE v.item_id=m.item_id "
                                 "AND v.profile_id=?)", (profile_id, profile_id))
        for row in missing:
            self._index(profile_id, row["item_id"], row["content"])
        statuses = STATUSES if include_suggested else (ACTIVE,)
        marks = ",".join("?" * len(statuses))
        rows = self._db.query("SELECT v.item_id, 1-vec_distance_cosine(v.embedding,?) AS similarity FROM memory_vectors "
                              "v JOIN memory_items m ON m.item_id=v.item_id AND m.profile_id=v.profile_id "
                              f"WHERE v.profile_id=? AND m.status IN ({marks})", (vector, profile_id, *statuses))
        return {r["item_id"]: r["similarity"] for r in rows if (r["similarity"] or 0) >= threshold}
