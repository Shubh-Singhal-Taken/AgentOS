"""P2: who and what a profile's work involves, from the structured parts of tool results (email headers, calendar
invitees, chat and repository authors, channel lists) and from the team directory.

Never stored: message bodies, subjects, snippets or chat text. A meeting keeps its bounded title because that is how
people refer to it. Automated senders (no-reply and the like) are skipped, and the person's own connected mailbox
address is "You", never another person. Long recipient lists are announcements, not collaboration, so only the first
few people on a message are linked to each other.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from email.utils import getaddresses
from itertools import combinations
from typing import Any

from agentos.db import Database, utc_now
from agentos.memory.graph_store import SELF, GraphStore, Link, Node, node
from agentos.team import TeamMember, TeamStore

log = logging.getLogger(__name__)

EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[A-Za-z]{2,}$")
AUTOMATED = re.compile(r"^(no-?reply|do-?not-?reply|notifications?|notify|mailer-daemon|postmaster|bounces?)"
                       r"([+._-].*)?$")
MAX_PEOPLE = 10  # people linked to you from one message
MAX_PAIRED = 6  # people on one message linked to each other
CHANNEL_ID = re.compile(r"^(?:[CGD][A-Z0-9]{8,}|\d{15,20})$")
TEAM_SIGNATURE_KEY = "graph.team:{profile_id}"
APPS = {"slack": "Slack", "discord": "Discord"}


@dataclass(frozen=True)
class Observed:
    nodes: tuple[Node, ...] = ()
    links: tuple[Link, ...] = ()

    @property
    def touched(self) -> tuple[Node, ...]:
        """Everything this observation mentions apart from the person themselves, in first-seen order."""
        seen: dict[tuple[str, str], Node] = {}
        for item in (*self.nodes, *(end for link in self.links for end in (link.src, link.dst))):
            if item != SELF:
                seen.setdefault((item.kind, item.key), item)
        return tuple(seen.values())


def people(header: object) -> list[Node]:
    """People in an address header ("Sam Lee <sam@example.com>, priya@example.com"), automated senders left out."""
    if isinstance(header, list | tuple):
        header = ", ".join(h for h in header if isinstance(h, str))
    if not isinstance(header, str):
        return []
    found: dict[str, Node] = {}
    for name, address in getaddresses([header]):
        addr = address.strip().lower()
        if not EMAIL.match(addr) or AUTOMATED.match(addr.split("@")[0]) or addr in found:
            continue
        shown = name.strip() if name.strip() and "@" not in name else addr  # a name can never pose as an address
        item = node("person", f"email:{addr}", shown)
        if item is not None:
            found[addr] = item
    return list(found.values())


def _list(output: Any) -> list[dict[str, Any]]:
    items = output if isinstance(output, list) else [output]
    return [item for item in items if isinstance(item, dict)]


def _unique(group: list[Node]) -> list[Node]:
    return list({p.key: p for p in group}.values())


def _correspondence(groups: list[list[Node]]) -> Observed:
    links: list[Link] = []
    for group in groups:
        others = group[:MAX_PEOPLE]
        links += [Link(SELF, "emailed", p) for p in others]
        links += [Link(a, "corresponded", b) for a, b in combinations(others[:MAX_PAIRED], 2)]
    return Observed(links=tuple(links))


def _mail(args: dict[str, Any], output: Any) -> Observed:
    groups = [people(m.get("from")) + people(m.get("to")) + people(m.get("cc")) for m in _list(output)]
    return _correspondence([_unique(g) for g in groups if g])


def _compose(args: dict[str, Any], output: Any) -> Observed:
    group = _unique(people(args.get("to")) + people(args.get("cc")))
    return _correspondence([group] if group else [])


def _freebusy(args: dict[str, Any], output: Any) -> Observed:
    return Observed(links=tuple(Link(SELF, "scheduled", p) for p in people(args.get("attendees"))[:MAX_PEOPLE]))


def _event(args: dict[str, Any], output: Any) -> Observed:
    result = output if isinstance(output, dict) else {}
    start = str(result.get("start") or args.get("start") or "")
    event_id = result.get("event_id") or f"{args.get('title')}@{start}"
    meeting = node("meeting", f"calendar:{event_id}", args.get("title"), start[:16] or None)
    if meeting is None:
        return Observed()
    attendees = people(args.get("attendees"))[:MAX_PEOPLE]
    return Observed(links=(Link(SELF, "attends", meeting), *(Link(p, "attends", meeting) for p in attendees)))


def _channel(app: str, name: object) -> Node | None:
    """A channel named the way people name it. A raw ID (Slack C0123ABCD, a Discord snowflake) is not a name, and
    would only make a second copy of a channel already known by its name, so it is skipped."""
    if not isinstance(name, str):
        return None
    bare = name.strip().lstrip("#")
    if CHANNEL_ID.match(bare):
        return None
    return node("channel", f"{app}:{bare.lower()}", f"#{bare}", APPS[app])


def _channel_list(args: dict[str, Any], output: Any) -> Observed:
    nodes = [_channel("slack", item.get("name")) for item in _list(output)]
    return Observed(nodes=tuple(n for n in nodes if n is not None))


def _authors(output: Any, app: str) -> list[Node]:
    names = {str(m["author"]).strip().lower(): m["author"] for m in _list(output)
             if isinstance(m.get("author"), str) and m["author"].strip()}
    nodes = [node("person", f"{app}:{key}", name) for key, name in names.items()]
    return [n for n in nodes if n is not None]


def _history(app: str) -> Callable[[dict[str, Any], Any], Observed]:
    def extract(args: dict[str, Any], output: Any) -> Observed:
        channel = _channel(app, args.get("channel"))
        if channel is None:
            return Observed()
        return Observed(nodes=(channel,), links=tuple(Link(p, "posts_in", channel) for p in _authors(output, app)))
    return extract


def _post(app: str) -> Callable[[dict[str, Any], Any], Observed]:
    def extract(args: dict[str, Any], output: Any) -> Observed:
        channel = _channel(app, args.get("channel"))
        return Observed(links=(Link(SELF, "posts_in", channel),)) if channel else Observed()
    return extract


def _repository(repo: object) -> Node | None:
    return node("project", f"github:{repo}", repo, "GitHub repository") if isinstance(repo, str) else None


def _repo_items(args: dict[str, Any], output: Any) -> Observed:
    project = _repository(args.get("repo"))
    if project is None:
        return Observed()
    return Observed(nodes=(project,),
                    links=tuple(Link(p, "contributes", project) for p in _authors(output, "github")))


def _new_issue(args: dict[str, Any], output: Any) -> Observed:
    project = _repository(args.get("repo"))
    return Observed(links=(Link(SELF, "contributes", project),)) if project else Observed()


EXTRACTORS: dict[str, Callable[[dict[str, Any], Any], Observed]] = {
    "gmail.search": _mail, "gmail.read": _mail, "gmail.send": _compose, "gmail.draft": _compose,
    "calendar.freebusy": _freebusy, "calendar.create_event": _event,
    "slack.list_channels": _channel_list, "slack.read_channel_history": _history("slack"),
    "slack.post_message": _post("slack"), "discord.read_channel": _history("discord"),
    "discord.post_message": _post("discord"),
    "github.list_issues": _repo_items, "github.list_pull_requests": _repo_items, "github.create_issue": _new_issue,
}


def observe(tool: str, args: object, output: object, *, own: frozenset[str] = frozenset()) -> Observed:
    """What one succeeded step's arguments and verified result say about people, channels, meetings and repos.
    `own` holds the person's own email addresses (their connected mailbox): those are "You", never someone else."""
    extract = EXTRACTORS.get(tool)
    if extract is None:
        return Observed()
    try:
        seen = extract(args if isinstance(args, dict) else {}, output)
    except (AttributeError, KeyError, TypeError, ValueError):
        log.warning("Could not read graph facts from a %s result", tool)
        return Observed()
    mine = {f"email:{address.lower()}" for address in own}
    if not mine:
        return seen
    return Observed(nodes=tuple(n for n in seen.nodes if n.key not in mine),
                    links=tuple(link for link in seen.links if link.src.key not in mine and link.dst.key not in mine))


# ---- team directory ------------------------------------------------------------------------------------------------

def team_node(member: TeamMember) -> Node | None:
    key = f"email:{member.email.lower()}" if member.email else f"team:{member.member_id}"
    return node("person", key, member.name, member.role or None)


def _signature(members: list[TeamMember]) -> str:
    rows = [(m.member_id, m.name, m.role, m.email, m.handle, m.reports_to) for m in members]
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def sync_team(db: Database, profile_id: str) -> bool:
    """Mirror the team directory into the graph: one person per member and who reports to whom. A changed manager
    closes the old relation (kept as history); a removed member's directory facts are removed. Returns False when the
    directory has not changed since the last sync."""
    members = TeamStore(db).list(profile_id)
    signature, key = _signature(members), TEAM_SIGNATURE_KEY.format(profile_id=profile_id)
    stored = db.query_one("SELECT value_json FROM settings WHERE key = ?", (key,))
    if stored is not None and json.loads(stored["value_json"]) == signature:
        return False
    graph, now = GraphStore(db), utc_now()
    by_id = {m.member_id: m for m in members}
    with db.transaction():
        old = {r["source"] for r in db.query("SELECT DISTINCT source FROM memory_provenance WHERE profile_id = ? AND "
                                             "source LIKE 'team:%'", (profile_id,))}
        for gone in old - {f"team:{m.member_id}" for m in members}:
            db.execute("DELETE FROM memory_provenance WHERE profile_id = ? AND source = ?", (profile_id, gone))
        for member in members:
            _sync_member(graph, profile_id, member, by_id, now)
        _retire_stale(db, profile_id, {n.key for n in map(team_node, members) if n is not None}, now)
        graph.collect(profile_id)
        db.execute("INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET"
                   " value_json = excluded.value_json, updated_at = excluded.updated_at",
                   (key, json.dumps(signature), now))
    return True


def _sync_member(graph: GraphStore, profile_id: str, member: TeamMember, by_id: dict[str, TeamMember],
                 now: str) -> None:
    item, source = team_node(member), f"team:{member.member_id}"
    if item is None:
        return
    graph.upsert(profile_id, item, source=source, at=now)
    manager = by_id.get(member.reports_to) if member.reports_to else None
    boss = team_node(manager) if manager else None
    if boss is not None:
        graph.relate(profile_id, Link(item, "reports_to", boss, exclusive=True), source=source, at=now)
    else:
        graph.close(profile_id, item, "reports_to", at=now)


def _retire_stale(db: Database, profile_id: str, wanted: set[str], now: str) -> None:
    """A person node the directory vouched for but that is no longer any current member's node (their email changed,
    or they left) stops being vouched for: its current manager relation closes (kept as history) and its directory
    observations go, so it keeps only what runs observed, under the name those runs used. This covers managers too:
    a manager's old node also carries their reports' observations, which go with it."""
    rows = db.query("SELECT DISTINCT e.entity_id, e.key FROM memory_provenance p JOIN memory_entities e ON "
                    "e.entity_id = p.target_id WHERE p.profile_id = ? AND p.source LIKE 'team:%' AND "
                    "e.kind = 'person'", (profile_id,))
    for row in rows:
        if row["key"] in wanted:
            continue
        db.execute("UPDATE memory_edges SET valid_to = ? WHERE src_id = ? AND relation = 'reports_to' AND valid_to IS "
                   "NULL AND expired_at IS NULL", (now, row["entity_id"]))
        db.execute("DELETE FROM memory_provenance WHERE target_id = ? AND source LIKE 'team:%'", (row["entity_id"],))
