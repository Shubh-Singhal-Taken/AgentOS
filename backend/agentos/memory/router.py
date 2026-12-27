"""Retrieval router: the memory the planner gets for a goal.

It reads what kind of question the goal is (about named people or things, a repeat of earlier work, a broad catch-up,
or anything else), asks every memory layer, and merges their answers by weighted reciprocal-rank fusion within a size
budget. The kind only changes the weights, so nothing a layer finds is dropped unless the budget is full.

Layers: saved facts and preferences (semantic search), the team directory, the graph (people, channels, meetings and
repositories the goal names, with their relations one and two steps away), the outline of a similar plan that
succeeded, and (for catch-ups) what was busiest in the person's apps this week.

The planner's interface is unchanged: (id, type, content, source) tuples. Graph lines are built from names other
people chose (email display names, chat handles), so their source marks them as untrusted data.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TypeVar

from agentos.adaptation import similar_successful_plan
from agentos.db import Database
from agentos.memory.graph_store import Entity, GraphStore, Neighbour
from agentos.memory.pipelines.episodic import ensure_projected
from agentos.memory.pipelines.structured import sync_team
from agentos.memory_store import MemoryStore
from agentos.orchestration.planner import RecalledMemory
from agentos.team import TeamStore

log = logging.getLogger(__name__)
T = TypeVar("T")
OwnAddresses = Callable[[], frozenset[str]]  # the person's own email addresses (their connected mailbox)

ENTITY, EPISODIC, BROAD, FACT = "entity", "episodic", "broad", "fact"
EPISODIC_CUES = re.compile(r"\b(again|last time|as before|like before|same as (before|last)|how did (we|i)|repeat|"
                           r"as usual)\b", re.IGNORECASE)
BROAD_CUES = re.compile(r"\b(what'?s (going on|new|happening)|catch me up|overview|recap|this week|morning brief|"
                        r"across (everything|my))\b", re.IGNORECASE)
SEED_KINDS = ("person", "project", "meeting", "channel")
HUB_KINDS = frozenset({"channel", "meeting", "project"})
WEIGHTS: dict[str, dict[str, float]] = {
    FACT: {"semantic": 1.0, "team": 0.9, "graph": 0.7, "episodic": 0.8, "recent": 0.0},
    ENTITY: {"semantic": 0.8, "team": 1.1, "graph": 1.2, "episodic": 0.7, "recent": 0.0},
    EPISODIC: {"semantic": 0.8, "team": 0.8, "graph": 0.9, "episodic": 1.4, "recent": 0.0},
    BROAD: {"semantic": 0.9, "team": 0.6, "graph": 0.8, "episodic": 0.7, "recent": 1.2},
}
RRF_K = 60
SEMANTIC_LIMIT = 5  # saved items per goal
TEAM_LIMIT = 8  # team members the goal names
MAX_SEEDS = 4  # graph entities the goal names
MAX_ITEMS = 14
BUDGET_CHARS = 4_000
LINE_CHARS = 300
NAMES_SHOWN = 4
MAX_HUBS = 2
RECENT_DAYS, RECENT_LIMIT = 7, 8
GRAPH_SOURCE = "graph"
RECENT_ID = "graphweek"

PHRASES: dict[tuple[str, bool], str] = {
    ("reports_to", True): "reports to {names}",
    ("reports_to", False): "manages {names}",
    ("emailed", False): "emails with {names}",
    ("emailed", True): "emails with {names}",
    ("corresponded", True): "on emails with {names}",
    ("corresponded", False): "on emails with {names}",
    ("scheduled", False): "{names} checked calendars with them",
    ("attends", True): "invited to {names}",
    ("attends", False): "invitees {names}",
    ("posts_in", True): "writes in {names}",
    ("posts_in", False): "people writing here: {names}",
    ("contributes", True): "works on {names}",
    ("contributes", False): "contributors {names}",
}


def classify(query: str, names_something: bool) -> str:
    if EPISODIC_CUES.search(query):
        return EPISODIC
    if BROAD_CUES.search(query):
        return BROAD
    return ENTITY if names_something else FACT


@dataclass(frozen=True)
class Routed:
    kind: str
    items: tuple[RecalledMemory, ...]


def fuse(lists: dict[str, list[RecalledMemory]], weights: dict[str, float]) -> tuple[RecalledMemory, ...]:
    """Weighted reciprocal-rank fusion: an item's score is the sum of weight / (k + rank) over the layers that found
    it. Highest first (ties keep the order found), at most MAX_ITEMS and BUDGET_CHARS of text."""
    scores: dict[str, float] = {}
    found: dict[str, tuple[int, RecalledMemory]] = {}
    for layer, items in lists.items():
        weight = weights.get(layer, 0.0)
        if weight <= 0:
            continue
        for rank, item in enumerate(items):
            scores[item[0]] = scores.get(item[0], 0.0) + weight / (RRF_K + rank + 1)
            found.setdefault(item[0], (len(found), item))
    ordered = sorted(found.items(), key=lambda entry: (-scores[entry[0]], entry[1][0]))
    chosen: list[RecalledMemory] = []
    used = 0
    for _, (_, item) in ordered:
        size = min(len(item[2]), LINE_CHARS)
        if len(chosen) < MAX_ITEMS and used + size <= BUDGET_CHARS:
            chosen.append(item)
            used += size
    return tuple(chosen)


def _names(entities: list[Entity]) -> str:
    shown = ["you" if e.is_self else e.name for e in entities[:NAMES_SHOWN]]
    more = len(entities) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def _header(entity: Entity) -> str:
    parts = [entity.kind]
    address = entity.key.split(":", 1)[-1]
    if entity.kind == "person" and "@" in address and address != entity.name.lower():
        parts.append(address)
    if entity.detail:
        parts.append(entity.detail)
    return f"{entity.name} ({' · '.join(parts)})"


def _tasks_line(tasks: list[Entity]) -> str:
    latest = tasks[0]
    status = f", {latest.detail}" if latest.detail else ""
    count = "an earlier task" if len(tasks) == 1 else f"{len(tasks)} earlier tasks"
    return f"came up in {count} (latest “{latest.name}”{status})"


def describe(graph: GraphStore, profile_id: str, entity: Entity) -> str:
    """One line for the planner: who or what this is, its current relations, and who is connected through the
    channels, meetings and repositories it shares (two steps away)."""
    near = graph.neighbours(profile_id, entity.entity_id)
    grouped: dict[tuple[str, bool], list[Entity]] = {}
    for n in near:
        grouped.setdefault((n.edge.relation, n.outgoing), []).append(n.other)
    facts = [PHRASES[key].format(names=_names(others)) for key, others in grouped.items() if key in PHRASES]
    tasks = grouped.get(("involved", False), [])
    if tasks:
        facts.append(_tasks_line(tasks))
    facts += _second_hop(graph, profile_id, entity, near)
    line = _header(entity) + (": " + "; ".join(facts) if facts else "")
    return line if len(line) <= LINE_CHARS else line[: LINE_CHARS - 1].rstrip() + "…"


def _second_hop(graph: GraphStore, profile_id: str, entity: Entity, near: list[Neighbour]) -> list[str]:
    hubs = [n.other for n in near if n.other.kind in HUB_KINDS and entity.kind == "person"][:MAX_HUBS]
    lines = []
    for hub in hubs:
        others = [n.other for n in graph.neighbours(profile_id, hub.entity_id)
                  if n.other.kind == "person" and not n.other.is_self and n.other.entity_id != entity.entity_id]
        if others:
            lines.append(f"via {hub.name}: {_names(others)}")
    return lines


def refresh_graph(db: Database, profile_id: str, *, own: frozenset[str] = frozenset()) -> None:
    """Bring the graph up to date with the team directory and finished runs. Memory helps planning but is never
    required for it, so a failure here is logged and recall continues with what is there."""
    try:
        sync_team(db, profile_id)
        ensure_projected(db, profile_id, own=own)
    except Exception:
        log.exception("Could not bring graph memory up to date")


def no_addresses() -> frozenset[str]:
    return frozenset()


class MemoryRouter:
    def __init__(self, db: Database, *, own_addresses: OwnAddresses = no_addresses,
                 clock: Callable[[], datetime] | None = None) -> None:
        self._db = db
        self._own = own_addresses
        self._clock = clock or (lambda: datetime.now(UTC))

    def recall(self, profile_id: str, query: str) -> tuple[RecalledMemory, ...]:
        return self.route(profile_id, query).items

    def route(self, profile_id: str, query: str) -> Routed:
        refresh_graph(self._db, profile_id, own=self._own())
        graph = GraphStore(self._db)
        seeds = self._guarded(lambda: graph.mentioned_in(profile_id, query, SEED_KINDS, limit=MAX_SEEDS))
        kind = classify(query, bool(seeds))
        lists = {
            "semantic": [(i.item_id, i.type, i.content, i.source or "manual")
                         for i in MemoryStore(self._db).search(profile_id, query, limit=SEMANTIC_LIMIT)],
            "team": self._team(profile_id, query),
            "graph": self._guarded(lambda: [(s.entity_id, GRAPH_SOURCE, describe(graph, profile_id, s),
                                             f"{GRAPH_SOURCE}:{s.entity_id}") for s in seeds]),
            "episodic": self._earlier_plan(profile_id, query),
            "recent": self._guarded(lambda: self._recent(graph, profile_id)) if kind == BROAD else [],
        }
        return Routed(kind, fuse(lists, WEIGHTS[kind]))

    @staticmethod
    def _guarded(read: Callable[[], list[T]]) -> list[T]:
        """A graph layer that fails is left out (and logged), so saved facts and the team still reach the planner."""
        try:
            return read()
        except Exception:
            log.exception("Graph memory could not be read for this goal")
            return []

    def _team(self, profile_id: str, query: str) -> list[RecalledMemory]:
        team = TeamStore(self._db)
        return [(m.member_id, "team", team.describe(profile_id, m), f"team:{m.member_id}")
                for m in team.mentioned_in(profile_id, query)[:TEAM_LIMIT]]

    def _earlier_plan(self, profile_id: str, query: str) -> list[RecalledMemory]:
        earlier = similar_successful_plan(self._db, profile_id, query)
        return [(earlier[0], "episode", earlier[1], f"plan:{earlier[0]}")] if earlier else []

    def _recent(self, graph: GraphStore, profile_id: str) -> list[RecalledMemory]:
        since = (self._clock() - timedelta(days=RECENT_DAYS)).astimezone(UTC).isoformat(
            timespec="milliseconds").replace("+00:00", "Z")  # the stored form (db.utc_now), so text order is time order
        busiest = graph.recent(profile_id, since, SEED_KINDS, limit=RECENT_LIMIT)
        if not busiest:
            return []
        text = f"Busiest in your apps in the last {RECENT_DAYS} days: " + ", ".join(
            f"{e.name} ({e.kind})" for e, _ in busiest)
        return [(RECENT_ID, GRAPH_SOURCE, text, f"{GRAPH_SOURCE}:week")]
