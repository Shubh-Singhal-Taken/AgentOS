"""Weekly stats for Home: work AgentOS finished for a person in the last seven days, and an estimate of the time it
saved them.

Only verified work counts. A step is counted when it reached "succeeded", which the executor sets only after the
tool's result was checked; failed, skipped, unverified and replaced steps are left out. The time saved is an
estimate: each counted step multiplied by the person's minutes for that tool. The defaults below are rough guesses
at how long the same step takes by hand. Each person can change them, and the UI always labels the figure as an
estimate.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from agentos.catalog import default_catalog
from agentos.db import Database, utc_now

WINDOW_DAYS = 7
WRITING = "writing"  # a step with no tool: the model drafts or summarises
MAX_MINUTES = 120
ESTIMATES_KEY = "stats.minutes:{profile_id}"
METHOD = ("Estimated: every step AgentOS finished and verified in the last 7 days, multiplied by your minutes for "
          "that kind of step. Failed, unverified and replaced steps are not counted.")

DEFAULT_MINUTES: dict[str, int] = {
    "files.search": 2, "files.read": 1, "files.move": 1, "files.delete": 1,
    "web.search": 3, "web.fetch": 2,
    "gmail.search": 2, "gmail.read": 2, "gmail.draft": 4, "gmail.send": 1,
    "calendar.freebusy": 3, "calendar.create_event": 2,
    "slack.list_channels": 1, "slack.read_channel_history": 3, "slack.post_message": 1,
    "github.list_issues": 2, "github.list_pull_requests": 2, "github.create_issue": 3,
    "discord.read_channel": 2, "discord.post_message": 1,
    "memory.search": 0, "memory.save": 0,
    WRITING: 3,
}
UNLISTED_MINUTES = 1  # a tool added later without a default


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _known_tools() -> set[str]:
    return {spec.name for spec in default_catalog()} | {WRITING}


def _default(tool: str) -> int:
    return DEFAULT_MINUTES.get(tool, UNLISTED_MINUTES)


def load_estimates(db: Database, profile_id: str) -> dict[str, int]:
    """Minutes per kind of step for this person: the defaults, replaced by any they saved."""
    row = db.query_one("SELECT value_json FROM settings WHERE key = ?", (ESTIMATES_KEY.format(profile_id=profile_id),))
    saved = json.loads(row["value_json"]) if row else {}
    merged = {tool: _default(tool) for tool in sorted(_known_tools())}
    if isinstance(saved, dict):
        merged.update({tool: v for tool, v in saved.items()
                       if tool in merged and type(v) is int and 0 <= v <= MAX_MINUTES})
    return merged


def save_estimates(db: Database, profile_id: str, minutes: Mapping[str, int]) -> dict[str, int]:
    """Replace some of this person's estimates. Unknown tools and out-of-range minutes are refused, not dropped."""
    known = _known_tools()
    for tool, value in minutes.items():
        if tool not in known:
            raise ValueError(f"There is no tool called {tool}.")
        if type(value) is not int or not 0 <= value <= MAX_MINUTES:
            raise ValueError(f"Minutes for {tool} must be a whole number from 0 to {MAX_MINUTES}.")
    merged = {**load_estimates(db, profile_id), **minutes}
    changed = {tool: v for tool, v in merged.items() if v != _default(tool)}  # only what differs from the defaults
    db.execute("INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET"
               " value_json = excluded.value_json, updated_at = excluded.updated_at",
               (ESTIMATES_KEY.format(profile_id=profile_id), json.dumps(changed, sort_keys=True), utc_now()))
    return load_estimates(db, profile_id)


def delete_estimates(db: Database, profile_id: str) -> None:
    db.execute("DELETE FROM settings WHERE key = ?", (ESTIMATES_KEY.format(profile_id=profile_id),))


def _run_counts(db: Database, profile_id: str, since: str) -> dict[str, int]:
    rows = db.query("SELECT status, COUNT(*) AS n FROM runs WHERE profile_id = ? AND created_at >= ? GROUP BY status",
                    (profile_id, since))
    by_status = {r["status"]: int(r["n"]) for r in rows}
    return {"succeeded": by_status.get("SUCCEEDED", 0), "partly_succeeded": by_status.get("PARTIALLY_SUCCEEDED", 0),
            "failed": by_status.get("FAILED", 0), "total": sum(by_status.values())}


def _verified_steps(db: Database, profile_id: str, since: str) -> dict[str, int]:
    rows = db.query("SELECT COALESCE(s.tool, ?) AS tool, COUNT(*) AS n FROM plan_steps s JOIN runs r USING (run_id)"
                    " WHERE r.profile_id = ? AND s.status = 'succeeded' AND s.superseded_by IS NULL"
                    " AND COALESCE(s.finished_at, r.created_at) >= ? GROUP BY 1", (WRITING, profile_id, since))
    return {r["tool"]: int(r["n"]) for r in rows}


def _approvals_given(db: Database, profile_id: str, since: str) -> int:
    row = db.query_one("SELECT COUNT(*) AS n FROM approvals WHERE decided_by = ? AND status = 'approved'"
                       " AND decided_at >= ?", (profile_id, since))
    return int(row["n"]) if row else 0


def week_stats(db: Database, profile_id: str, now: datetime) -> dict[str, Any]:
    """Counts for the seven days before `now` (a timezone-aware time), read from the database only."""
    since = _iso(now - timedelta(days=WINDOW_DAYS))
    estimates = load_estimates(db, profile_id)
    steps = _verified_steps(db, profile_id, since)
    by_tool = sorted(({"tool": tool, "steps": n, "minutes_each": estimates.get(tool, UNLISTED_MINUTES),
                       "minutes": n * estimates.get(tool, UNLISTED_MINUTES)} for tool, n in steps.items()),
                     key=lambda row: (-row["minutes"], row["tool"]))
    return {
        "period": {"start": since, "end": _iso(now), "days": WINDOW_DAYS},
        "runs": _run_counts(db, profile_id, since),
        "steps_automated": sum(steps.values()),
        "approvals_given": _approvals_given(db, profile_id, since),
        "estimated_minutes_saved": sum(row["minutes"] for row in by_tool),
        "by_tool": by_tool,
        "is_estimate": True,
        "method": METHOD,
    }
