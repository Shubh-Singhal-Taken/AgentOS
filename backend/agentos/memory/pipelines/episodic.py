"""P1: each finished run becomes a task in the graph, linked to the tools it used and to what its succeeded steps
touched (people, channels, meetings, repositories) plus the team members its goal names.

Only verified results are read: a step counts once it succeeded and was not replaced by recovery replanning. A task is
named by a short, secret-redacted excerpt of its goal; no output text is stored. Each run is projected once.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from agentos.db import Database, utc_now
from agentos.memory.graph_store import GraphStore, Link, Node, node
from agentos.memory.pipelines.structured import observe, team_node
from agentos.orchestration.states import TERMINAL
from agentos.privacy import excerpt
from agentos.team import TeamStore

log = logging.getLogger(__name__)

BACKFILL_BATCH = 50  # earlier runs projected per recall, newest first
MAX_INVOLVED = 20
TASK_NAME_CHARS = 80
FINISHED = tuple(status.value for status in TERMINAL)
SUCCEEDED_STEP = "succeeded"


def _loads(text: str | None) -> Any:
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


def project_run(db: Database, run_id: str, *, own: frozenset[str] = frozenset()) -> bool:
    """Add a finished run to its owner's graph. False when the run is unfinished or missing, or was already added as
    it finished then. A run that finished again after a retry is added again: observations are idempotent, so this
    only adds what the retried steps found and updates the task's outcome. `own` holds the person's own addresses.
    Everything is read and written in one transaction, so a run deleted meanwhile leaves nothing behind."""
    with db.transaction():
        run = db.query_one("SELECT run_id, profile_id, goal_text, status, created_at, finished_at FROM runs WHERE "
                           "run_id = ?", (run_id,))
        if run is None or run["status"] not in FINISHED:
            return False
        done = db.query_one("SELECT finished_at FROM memory_graph_runs WHERE run_id = ?", (run_id,))
        if done is not None and done["finished_at"] == run["finished_at"]:
            return False
        steps = db.query("SELECT tool, status, args_json, result_json FROM plan_steps WHERE run_id = ? AND "
                         "superseded_by IS NULL ORDER BY ordinal", (run_id,))
        _project(db, run, steps, own)
        db.execute("INSERT INTO memory_graph_runs (run_id, profile_id, finished_at, projected_at) VALUES (?, ?, ?, ?) "
                   "ON CONFLICT(run_id) DO UPDATE SET finished_at = excluded.finished_at, "
                   "projected_at = excluded.projected_at", (run_id, run["profile_id"], run["finished_at"], utc_now()))
    return True


def _project(db: Database, run: Any, steps: list[Any], own: frozenset[str]) -> None:
    run_id, profile_id, at = run["run_id"], run["profile_id"], run["finished_at"] or run["created_at"]
    source = f"run:{run_id}"
    task = node("task", run_id, excerpt(run["goal_text"], TASK_NAME_CHARS), f"{run['status']} on {at[:10]}")
    graph = GraphStore(db)

    def link(item: Link) -> None:
        graph.relate(profile_id, item, source=source, run_id=run_id, at=at)

    involved: dict[tuple[str, str], Node] = {}
    for step in steps:
        tool = node("tool", step["tool"], step["tool"]) if step["tool"] else None
        if tool is None:
            continue
        if task is not None:
            link(Link(task, "used_tool", tool))
        if step["status"] != SUCCEEDED_STEP:
            continue
        seen = observe(step["tool"], _loads(step["args_json"]), _loads(step["result_json"]), own=own)
        for item in seen.nodes:
            graph.upsert(profile_id, item, source=source, run_id=run_id, at=at)
        for relation in seen.links:
            link(relation)
        for item in seen.touched:
            involved.setdefault((item.kind, item.key), item)
    for member in TeamStore(db).mentioned_in(profile_id, run["goal_text"]):
        person = team_node(member)
        if person is not None:
            involved.setdefault((person.kind, person.key), person)
    if task is not None:
        graph.upsert(profile_id, task, source=source, run_id=run_id, at=at)  # a retry updates the outcome shown
        for item in list(involved.values())[:MAX_INVOLVED]:
            link(Link(task, "involved", item))


def ensure_projected(db: Database, profile_id: str, *, own: frozenset[str] = frozenset(),
                     limit: int = BACKFILL_BATCH) -> int:
    """Project this profile's finished runs that are not in the graph as they finished (runs from before graph
    memory existed, retried runs, or runs whose projection failed), newest first. Returns how many were added."""
    marks = ",".join("?" * len(FINISHED))
    rows = db.query(f"SELECT run_id FROM runs r WHERE profile_id = ? AND status IN ({marks}) AND NOT EXISTS (SELECT 1 "
                    "FROM memory_graph_runs g WHERE g.run_id = r.run_id AND g.finished_at IS r.finished_at) "
                    "ORDER BY created_at DESC LIMIT ?", (profile_id, *FINISHED, limit))
    added = 0
    for row in rows:
        try:
            added += project_run(db, row["run_id"], own=own)
        except Exception:  # one bad run must not keep the rest of memory from planning
            log.exception("Could not add run %s to graph memory", row["run_id"])
    return added
