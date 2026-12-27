"""Runs that start without anyone pressing Run (the morning brief) are limited to a fixed list of read-only tools.

The list is stored on the run, so it survives a restart, and the executor checks it twice: when recovery replanning
proposes replacement steps, and again just before any step is dispatched. A step outside the list, or one that is
not Read tier or needs approval, is refused instead of run.
"""
from __future__ import annotations

import json
from collections.abc import Iterable

from agentos.db import Database

REFUSED = ("This run started without anyone pressing Run, so it may only read with a fixed set of tools. "
           "This step was not run; review it and run it yourself if you want it.")


def restrict(db: Database, run_id: str, tools: Iterable[str]) -> None:
    db.execute("UPDATE runs SET unattended_tools_json = ? WHERE run_id = ?", (json.dumps(sorted(set(tools))), run_id))


def allowed_tools(db: Database, run_id: str) -> frozenset[str] | None:
    """The tools this run may use, or None when a person started it (no extra limit)."""
    row = db.query_one("SELECT unattended_tools_json FROM runs WHERE run_id = ?", (run_id,))
    if row is None or row["unattended_tools_json"] is None:
        return None
    value = json.loads(row["unattended_tools_json"])
    return frozenset(str(tool) for tool in value) if isinstance(value, list) else frozenset()


def permits(allowed: frozenset[str] | None, tool: str | None, read_tier: bool, requires_approval: bool) -> bool:
    """A writing step (no tool) is always allowed; a tool step only if listed, Read tier and approval-free."""
    if allowed is None or tool is None:
        return True
    return tool in allowed and read_tier and not requires_approval
