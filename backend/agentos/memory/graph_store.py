"""Graph memory: the people, projects, meetings, channels, tasks and tools a profile's work involves, and how they
relate, in the same SQLite file as everything else (no graph server).

Relations are bi-temporal. valid_from/valid_to say when a fact held as far as AgentOS saw it; recorded_at/expired_at say
when AgentOS learned it and when it stopped believing it. A newer fact that contradicts an exclusive relation (someone's
manager) closes the old row instead of deleting it, so history stays.

Provenance: every entity and relation lists the sources that observed it (`team:<member>`, `run:<run>`). Removing a
source's observations (a deleted run or team member) removes whatever nothing else observed. Forgetting an entity
removes it, its relations and their observations. Every query is filtered by profile.

Names come from email headers and chat, which other people control: they are bounded, refused when they look like a
secret, and only ever handed to the planner as untrusted data.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any

from agentos.db import Database, utc_now
from agentos.secret_scan import find_secret

KINDS = ("person", "project", "meeting", "channel", "file", "app", "task", "topic", "tool")
OBSERVED, SUGGESTED, CONFIRMED = "observed", "suggested", "confirmed"
RECALLABLE = (OBSERVED, CONFIRMED)  # suggested facts are never recalled until the person confirms them
SELF_KEY, SELF_NAME = "self", "You"
MAX_NAME, MAX_KEY, MAX_DETAIL = 100, 200, 120
MAX_LIST = 500
MAX_NEIGHBOURS = 60
MAX_CANDIDATES = 5_000  # entities scanned for names a goal mentions
MIN_MATCH = 3
MIN_BARE_MATCH = 4  # a channel name without '#', a repository name without its owner
RELATIONS: dict[str, str] = {
    "reports_to": "reports to",
    "emailed": "emails with",
    "corresponded": "on emails with",
    "scheduled": "checked calendars with",
    "attends": "invited to",
    "posts_in": "writes in",
    "contributes": "works on",
    "used_tool": "used",
    "involved": "involved",
}
SYMMETRIC = frozenset({"corresponded"})
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def clean_text(value: object, limit: int) -> str | None:
    """One bounded line, or None when empty, not text, or it looks like a secret."""
    if not isinstance(value, str):
        return None
    text = " ".join(CONTROL.sub(" ", value).split())
    if not text or find_secret(text):
        return None
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


@dataclass(frozen=True)
class Node:
    kind: str
    key: str
    name: str
    detail: str | None = None


SELF = Node("person", SELF_KEY, SELF_NAME)


def node(kind: str, key: object, name: object, detail: object = None) -> Node | None:
    """A validated node, or None when its key or name is unusable."""
    if kind not in KINDS:
        raise ValueError(f"Unknown entity kind {kind}.")
    clean_key, clean_name = clean_text(key, MAX_KEY), clean_text(name, MAX_NAME)
    if not clean_key or not clean_name or clean_key.lower() == SELF_KEY:
        return None
    return Node(kind, clean_key.lower(), clean_name, clean_text(detail, MAX_DETAIL))


@dataclass(frozen=True)
class Link:
    src: Node
    relation: str
    dst: Node
    exclusive: bool = False  # the source holds at most one current relation of this kind (a manager)


@dataclass(frozen=True)
class Entity:
    entity_id: str
    kind: str
    key: str
    name: str
    detail: str | None
    trust: str
    created_at: str
    last_seen_at: str

    @property
    def is_self(self) -> bool:
        return self.key == SELF_KEY

    def to_dict(self) -> dict[str, Any]:
        return {"entity_id": self.entity_id, "kind": self.kind, "name": self.name, "detail": self.detail,
                "trust": self.trust, "created_at": self.created_at, "last_seen_at": self.last_seen_at,
                "is_self": self.is_self}


@dataclass(frozen=True)
class Edge:
    edge_id: str
    src_id: str
    relation: str
    dst_id: str
    trust: str
    valid_from: str
    valid_to: str | None
    recorded_at: str
    expired_at: str | None
    last_seen_at: str

    @property
    def current(self) -> bool:
        return self.valid_to is None and self.expired_at is None


@dataclass(frozen=True)
class Neighbour:
    edge: Edge
    other: Entity
    outgoing: bool  # True when the entity asked about is the relation's source


def _entity(row: sqlite3.Row) -> Entity:
    return Entity(row["entity_id"], row["kind"], row["key"], row["name"], row["detail"], row["trust"],
                  row["created_at"], row["last_seen_at"])


def _edge(row: sqlite3.Row) -> Edge:
    return Edge(row["edge_id"], row["src_id"], row["relation"], row["dst_id"], row["trust"], row["valid_from"],
                row["valid_to"], row["recorded_at"], row["expired_at"], row["last_seen_at"])


def _fingerprint(kind: str, key: str) -> str:
    return hashlib.sha256(f"{kind}:{key}".encode()).hexdigest()


def _marks(values: tuple[str, ...]) -> str:
    return ",".join("?" * len(values))


def _words(text: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w@.#]){re.escape(text)}(?![\w@])")


class GraphStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    # ---- writing ----------------------------------------------------------------------------------------------

    def upsert(self, profile_id: str, item: Node, *, source: str, run_id: str | None = None,
               at: str | None = None) -> str | None:
        """The entity's ID, creating it if new, and a record that `source` observed it under this name. None when the
        person told AgentOS to forget it. Its shown name follows its sources (see _rename)."""
        when = at or utc_now()
        with self._db.transaction():
            if self.is_forgotten(profile_id, item):
                return None
            row = self._db.query_one("SELECT entity_id FROM memory_entities WHERE profile_id = ? AND kind = ? AND "
                                     "key = ?", (profile_id, item.kind, item.key))
            if row is None:
                entity_id = uuid.uuid4().hex
                self._db.execute("INSERT INTO memory_entities (entity_id, profile_id, kind, key, name, detail, trust,"
                                 " created_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                 (entity_id, profile_id, item.kind, item.key, item.name, item.detail, OBSERVED,
                                  utc_now(), when))
            else:
                entity_id = row["entity_id"]
            if self._observe(profile_id, entity_id, source, run_id, when, item):
                self._db.execute("UPDATE memory_entities SET last_seen_at = MAX(last_seen_at, ?) WHERE entity_id = ?",
                                 (when, entity_id))
            if item.key != SELF_KEY:
                self._rename(profile_id, entity_id)
        return entity_id

    def relate(self, profile_id: str, link: Link, *, source: str, run_id: str | None = None,
               at: str | None = None) -> str | None:
        """The current relation's ID, opening it if new; None when either end was forgotten or both are the same.
        An exclusive relation closes the source's other current relations of the same kind: they held until `at`, and
        stay as history. valid_from is the earliest observation, whatever order runs are added in."""
        if link.relation not in RELATIONS:
            raise ValueError(f"Unknown relation {link.relation}.")
        src, dst = link.src, link.dst
        if link.relation in SYMMETRIC and (src.kind, src.key) > (dst.kind, dst.key):
            src, dst = dst, src
        when = at or utc_now()
        with self._db.transaction():
            src_id = self.upsert(profile_id, src, source=source, run_id=run_id, at=when)
            dst_id = self.upsert(profile_id, dst, source=source, run_id=run_id, at=when)
            if src_id is None or dst_id is None or src_id == dst_id:
                return None
            if link.exclusive:
                self._db.execute("UPDATE memory_edges SET valid_to = ? WHERE profile_id = ? AND src_id = ? AND "
                                 "relation = ? AND dst_id != ? AND valid_to IS NULL AND expired_at IS NULL",
                                 (when, profile_id, src_id, link.relation, dst_id))
            row = self._db.query_one("SELECT edge_id FROM memory_edges WHERE src_id = ? AND relation = ? AND "
                                     "dst_id = ? AND valid_to IS NULL AND expired_at IS NULL",
                                     (src_id, link.relation, dst_id))
            if row is None:
                edge_id = uuid.uuid4().hex
                self._db.execute("INSERT INTO memory_edges (edge_id, profile_id, src_id, relation, dst_id, trust,"
                                 " valid_from, recorded_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                 (edge_id, profile_id, src_id, link.relation, dst_id, OBSERVED, when, utc_now(), when))
            else:
                edge_id = row["edge_id"]
            if self._observe(profile_id, edge_id, source, run_id, when):
                self._db.execute("UPDATE memory_edges SET last_seen_at = MAX(last_seen_at, ?), valid_from = "
                                 "MIN(valid_from, ?) WHERE edge_id = ?", (when, when, edge_id))
        return edge_id

    def close(self, profile_id: str, item: Node, relation: str, *, at: str | None = None) -> int:
        """End every current `relation` from this entity (it no longer holds). Returns how many closed."""
        row = self._db.query_one("SELECT entity_id FROM memory_entities WHERE profile_id = ? AND kind = ? AND key = ?",
                                 (profile_id, item.kind, item.key))
        if row is None:
            return 0
        return self._db.execute("UPDATE memory_edges SET valid_to = ? WHERE profile_id = ? AND src_id = ? AND "
                                "relation = ? AND valid_to IS NULL AND expired_at IS NULL",
                                (at or utc_now(), profile_id, row["entity_id"], relation)).rowcount

    def drop_source(self, profile_id: str, source: str) -> int:
        """Remove one source's observations, then whatever nothing else observed. Returns observations removed."""
        with self._db.transaction():
            removed = self._db.execute("DELETE FROM memory_provenance WHERE profile_id = ? AND source = ?",
                                       (profile_id, source)).rowcount
            self.collect(profile_id)
        return removed

    def drop_run(self, profile_id: str, run_id: str) -> int:
        """Remove everything a run observed (inside the caller's transaction when there is one)."""
        with self._db.transaction():
            removed = self._db.execute("DELETE FROM memory_provenance WHERE profile_id = ? AND run_id = ?",
                                       (profile_id, run_id)).rowcount
            self._db.execute("DELETE FROM memory_graph_runs WHERE run_id = ? AND profile_id = ?", (run_id, profile_id))
            self.collect(profile_id)
        return removed

    def forget(self, profile_id: str, entity_id: str) -> int | None:
        """Delete an entity with its relations and their observations, and keep a fingerprint of its kind and key so
        nothing learns it again (a retried run, a later email, a directory sync). Returns how many relations went, or
        None when the profile has no such entity. The profile's own node ("You") cannot be forgotten."""
        with self._db.transaction():
            entity = self.get(profile_id, entity_id)
            if entity is None or entity.is_self:
                return None
            row = self._db.query_one("SELECT COUNT(*) AS n FROM memory_edges WHERE profile_id = ? AND "
                                     "(src_id = ? OR dst_id = ?)", (profile_id, entity_id, entity_id))
            self._db.execute("INSERT OR IGNORE INTO memory_forgotten (profile_id, key_sha256, forgotten_at) VALUES "
                             "(?, ?, ?)", (profile_id, _fingerprint(entity.kind, entity.key), utc_now()))
            self._db.execute("DELETE FROM memory_entities WHERE entity_id = ? AND profile_id = ?",
                             (entity_id, profile_id))
            return int(row["n"]) if row else 0

    def is_forgotten(self, profile_id: str, item: Node) -> bool:
        return self._db.query_one("SELECT 1 FROM memory_forgotten WHERE profile_id = ? AND key_sha256 = ?",
                                  (profile_id, _fingerprint(item.kind, item.key))) is not None

    def _observe(self, profile_id: str, target_id: str, source: str, run_id: str | None, at: str,
                 item: Node | None = None) -> bool:
        """Record (or refresh) what `source` saw, and what it called an entity. True when it is a new observation."""
        name, detail = (item.name, item.detail) if item else (None, None)
        if self._db.query_one("SELECT 1 FROM memory_provenance WHERE target_id = ? AND source = ?",
                              (target_id, source)) is not None:
            if item is not None:
                self._db.execute("UPDATE memory_provenance SET name = ?, detail = ? WHERE target_id = ? AND source = ?",
                                 (name, detail, target_id, source))
            return False
        self._db.execute("INSERT INTO memory_provenance (target_id, profile_id, source, run_id, observed_at, name,"
                         " detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (target_id, profile_id, source, run_id, at, name, detail))
        return True

    def _rename(self, profile_id: str, entity_id: str | None = None) -> None:
        """An entity's shown name and detail come from its remaining sources: the team directory first (the person's
        own word), otherwise the most recent observation. So a name or role learned only from a deleted run or a
        removed team member goes with it."""
        scope, params = (("entity_id = ?", (entity_id,)) if entity_id
                         else ("profile_id = ? AND key != ?", (profile_id, SELF_KEY)))
        best = ("SELECT {col} FROM memory_provenance p WHERE p.target_id = memory_entities.entity_id AND p.name IS NOT "
                "NULL ORDER BY (p.source LIKE 'team:%') DESC, p.observed_at DESC, p.rowid DESC LIMIT 1")
        self._db.execute(f"UPDATE memory_entities SET name = ({best.format(col='name')}), "  # noqa: S608
                         f"detail = ({best.format(col='detail')}) WHERE {scope} AND EXISTS (SELECT 1 FROM "
                         "memory_provenance p WHERE p.target_id = memory_entities.entity_id AND p.name IS NOT NULL)",
                         params)

    def collect(self, profile_id: str) -> None:
        """Delete relations, then entities (never "You"), that no source observes any more, then name what is left
        from the sources that remain."""
        self._db.execute("DELETE FROM memory_edges WHERE profile_id = ? AND NOT EXISTS (SELECT 1 FROM "
                         "memory_provenance p WHERE p.target_id = memory_edges.edge_id)", (profile_id,))
        self._db.execute("DELETE FROM memory_entities WHERE profile_id = ? AND key != ? AND NOT EXISTS (SELECT 1 FROM "
                         "memory_provenance p WHERE p.target_id = memory_entities.entity_id)", (profile_id, SELF_KEY))
        self._rename(profile_id)

    # ---- reading ----------------------------------------------------------------------------------------------

    def get(self, profile_id: str, entity_id: str) -> Entity | None:
        row = self._db.query_one("SELECT * FROM memory_entities WHERE entity_id = ? AND profile_id = ?",
                                 (entity_id, profile_id))
        return _entity(row) if row else None

    def find(self, profile_id: str, item: Node) -> Entity | None:
        row = self._db.query_one("SELECT * FROM memory_entities WHERE profile_id = ? AND kind = ? AND key = ?",
                                 (profile_id, item.kind, item.key))
        return _entity(row) if row else None

    def list(self, profile_id: str, *, kind: str | None = None, q: str | None = None,
             limit: int = 200) -> list[tuple[Entity, int]]:
        """Entities with their number of current relations, most recently seen first."""
        current = "FROM memory_edges WHERE profile_id = ? AND valid_to IS NULL AND expired_at IS NULL"
        sql = (f"SELECT e.*, COALESCE(c.n, 0) AS relations FROM memory_entities e LEFT JOIN (SELECT id, COUNT(*) AS n "
               f"FROM (SELECT src_id AS id {current} UNION ALL SELECT dst_id {current}) GROUP BY id) c "
               "ON c.id = e.entity_id WHERE e.profile_id = ?")
        params: list[Any] = [profile_id, profile_id, profile_id]
        if kind:
            sql += " AND e.kind = ?"
            params.append(kind)
        if q and q.strip():
            sql += " AND e.name LIKE ? ESCAPE '\\'"
            params.append("%" + re.sub(r"([%_\\])", r"\\\1", q.strip()) + "%")
        rows = self._db.query(sql + " ORDER BY e.last_seen_at DESC LIMIT ?", (*params, min(limit, MAX_LIST)))
        return [(_entity(r), int(r["relations"])) for r in rows]

    def edges(self, profile_id: str, entity_id: str, *, history: bool = False) -> list[Edge]:
        sql = "SELECT * FROM memory_edges WHERE profile_id = ? AND (src_id = ? OR dst_id = ?)"
        if not history:
            sql += " AND valid_to IS NULL AND expired_at IS NULL"
        rows = self._db.query(sql + " ORDER BY last_seen_at DESC LIMIT ?",
                              (profile_id, entity_id, entity_id, MAX_LIST))
        return [_edge(r) for r in rows]

    def neighbours(self, profile_id: str, entity_id: str, *, limit: int = MAX_NEIGHBOURS) -> list[Neighbour]:
        """Current, recallable relations of an entity with the entity at the other end, most recent first."""
        marks = _marks(RECALLABLE)
        rows = self._db.query(
            "SELECT g.*, e.entity_id AS o_id, e.kind AS o_kind, e.key AS o_key, e.name AS o_name, e.detail AS o_detail,"
            " e.trust AS o_trust, e.created_at AS o_created, e.last_seen_at AS o_seen FROM memory_edges g JOIN "
            "memory_entities e ON e.entity_id = CASE WHEN g.src_id = ? THEN g.dst_id ELSE g.src_id END "
            f"WHERE g.profile_id = ? AND (g.src_id = ? OR g.dst_id = ?) AND g.trust IN ({marks}) AND e.trust IN "
            f"({marks}) AND g.valid_to IS NULL AND g.expired_at IS NULL ORDER BY g.last_seen_at DESC LIMIT ?",
            (entity_id, profile_id, entity_id, entity_id, *RECALLABLE, *RECALLABLE, limit))
        return [Neighbour(_edge(r), Entity(r["o_id"], r["o_kind"], r["o_key"], r["o_name"], r["o_detail"],
                                           r["o_trust"], r["o_created"], r["o_seen"]), r["src_id"] == entity_id)
                for r in rows]

    def sources(self, profile_id: str, target_id: str) -> list[str]:
        rows = self._db.query("SELECT source FROM memory_provenance WHERE profile_id = ? AND target_id = ? "
                              "ORDER BY observed_at DESC LIMIT 50", (profile_id, target_id))
        return [r["source"] for r in rows]

    def mentioned_in(self, profile_id: str, text: str, kinds: tuple[str, ...], *, limit: int) -> list[Entity]:
        """Recallable entities the text names: a full name, an email address, '#channel', a repository, or (for people
        in the team directory, channels and repositories) a first name or bare name. Longest match first."""
        lowered = text.lower()
        rows = self._db.query(f"SELECT * FROM memory_entities WHERE profile_id = ? AND kind IN ({_marks(kinds)}) AND "
                              f"key != ? AND trust IN ({_marks(RECALLABLE)}) ORDER BY last_seen_at DESC LIMIT ?",
                              (profile_id, *kinds, SELF_KEY, *RECALLABLE, MAX_CANDIDATES))
        team = {r["target_id"] for r in self._db.query("SELECT target_id FROM memory_provenance WHERE profile_id = ? "
                                                       "AND source LIKE 'team:%'", (profile_id,))}
        found: list[tuple[int, int, Entity]] = []
        for order, row in enumerate(rows):
            entity = _entity(row)
            best = max((len(a) for a in _aliases(entity, entity.entity_id in team)
                        if a in lowered and _words(a).search(lowered)), default=0)
            if best:
                found.append((-best, order, entity))
        return [entity for _, _, entity in sorted(found, key=lambda f: (f[0], f[1]))[:limit]]

    def recent(self, profile_id: str, since: str, kinds: tuple[str, ...], *, limit: int) -> list[tuple[Entity, int]]:
        """Entities with the most relations seen since `since`, busiest first."""
        rows = self._db.query(
            "SELECT e.*, COUNT(g.edge_id) AS n FROM memory_entities e JOIN memory_edges g ON (g.src_id = e.entity_id "
            f"OR g.dst_id = e.entity_id) WHERE e.profile_id = ? AND e.kind IN ({_marks(kinds)}) AND e.key != ? AND "
            f"e.trust IN ({_marks(RECALLABLE)}) AND g.trust IN ({_marks(RECALLABLE)}) AND g.last_seen_at >= ? AND "
            "g.valid_to IS NULL AND g.expired_at IS NULL GROUP BY e.entity_id ORDER BY n DESC, e.last_seen_at DESC "
            "LIMIT ?", (profile_id, *kinds, SELF_KEY, *RECALLABLE, *RECALLABLE, since, limit))
        return [(_entity(r), int(r["n"])) for r in rows]


def _aliases(entity: Entity, in_team: bool) -> set[str]:
    """How a goal may name an entity. A person outside the team directory is named only by their address: anyone can
    send mail as "Sam Lee", so a display name alone must never stand for a real person."""
    name = entity.name.lower()
    key = entity.key.split(":", 1)[-1]
    if entity.kind == "person":
        names = {key} if "@" in key else set()
        if in_team:
            names |= {name, name.split()[0]} if name.split() else set()
        return {n for n in names if len(n) >= MIN_MATCH}
    names = {name} if re.search(r"[^\W\d_]", name) else set()
    if entity.kind == "channel":
        bare = name.lstrip("#")
        names.add("#" + bare)
        if len(bare) >= MIN_BARE_MATCH:
            names.add(bare)
    elif entity.kind == "project":
        names.add(key)
        repo = key.rsplit("/", 1)[-1]
        if len(repo) >= MIN_BARE_MATCH:
            names.add(repo)
    return {n for n in names if len(n) >= MIN_MATCH}
