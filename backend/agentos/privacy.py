"""W07 privacy: keep private content out of the audit trail, and delete a run or a whole profile on request.

The audit log is append-only and hash-chained, so anything written there stays forever. Events therefore carry a short,
secret-redacted excerpt, the length and a SHA-256 fingerprint of free text (goals, answers, message bodies) instead of
the text itself. The fingerprint lets someone holding the original prove it matches; it does not reveal it.

Deleting a run removes its plan, approvals, tool calls, attempts, the memory derived from it (including what graph
memory learned only from it) and the agent's replies about it in conversation threads (the person's own turns stay,
unlinked). Its audit events stay, as the chain requires; after this change they hold only excerpts and metadata. Events
written before it may still contain full goals, which is recorded as a known limitation.
"""
from __future__ import annotations

import hashlib
from typing import Any

from agentos.db import Database
from agentos.governance import Role
from agentos.memory.graph_store import GraphStore
from agentos.orchestration.states import RunStatus
from agentos.secret_scan import redact_secrets

EXCERPT_CHARS = 80
SUMMARY_CHARS = 160
SHORT_VALUE_CHARS = 40
# A run in one of these states is being worked on; deleting it under the executor would corrupt the run.
BUSY: frozenset[str] = frozenset({RunStatus.CREATED, RunStatus.PLANNING, RunStatus.QUEUED, RunStatus.RUNNING,
                                  RunStatus.WAITING_FOR_APPROVAL, RunStatus.RETRYING})
RUN_TABLES = ("memory_usage", "action_attempts", "tool_calls", "approvals", "replans", "plan_steps")
# Graph tables go relations first, then entities they point at.
PROFILE_TABLES = ("memory_usage", "memory_items", "recommendation_states", "team_members", "thread_turns", "threads",
                  "memory_graph_runs", "memory_provenance", "memory_edges", "memory_entities")
# Per-person rows in the settings table.
PROFILE_SETTING_KEYS = ("stats.minutes:{profile_id}", "brief:{profile_id}", "graph.team:{profile_id}")


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def excerpt(text: str | None, limit: int = EXCERPT_CHARS) -> str | None:
    """The first `limit` characters with secrets redacted, marked with an ellipsis when cut."""
    if text is None:
        return None
    clean = redact_secrets(" ".join(str(text).split()))
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def text_fields(name: str, text: str | None) -> dict[str, Any]:
    """Audit fields for one piece of free text: an excerpt under `name`, plus its length and fingerprint."""
    if text is None:
        return {name: None}
    return {name: excerpt(text), f"{name}_chars": len(text), f"{name}_sha256": fingerprint(text)}


def args_summary(args: Any) -> Any:
    """Tool arguments for the audit trail: short values kept (channel, recipient, ID), long text reduced to an excerpt,
    length and fingerprint. The exact payload stays bound to the approval through its payload hash."""
    if isinstance(args, dict):
        return {key: args_summary(value) for key, value in args.items()}
    if isinstance(args, list | tuple):
        return [args_summary(value) for value in args]
    if isinstance(args, str) and len(args) > SHORT_VALUE_CHARS:
        return {"excerpt": excerpt(args, SHORT_VALUE_CHARS), "chars": len(args), "sha256": fingerprint(args)}
    if isinstance(args, str):
        return redact_secrets(args)
    return args


def _derived_memory(profile_id: str, run_id: str) -> tuple[str, tuple[str, ...]]:
    """Memory that exists only because of this run: its Episode, its rating and any suggestion it left unconfirmed.
    Items the person confirmed are their own knowledge and are kept."""
    return ("profile_id = ? AND (source = ? OR source LIKE ? OR (source = ? AND status = 'suggested'))",
            (profile_id, f"episode:{run_id}", f"feedback:{run_id}:%", f"run:{run_id}"))


def delete_run_rows(db: Database, run_id: str, profile_id: str) -> dict[str, int]:
    """Delete one run and everything private derived from it, inside the caller's transaction. Returns row counts."""
    where, params = _derived_memory(profile_id, run_id)
    counts = {"memory_items": db.execute(f"DELETE FROM memory_items WHERE {where}", params).rowcount}  # noqa: S608
    for table in RUN_TABLES:
        counts[table] = db.execute(f"DELETE FROM {table} WHERE run_id = ?", (run_id,)).rowcount  # noqa: S608
    # The agent's replies about this run can quote its emails and files, so they go with it. The person's own turns
    # are their words: they stay, only the link to the deleted run goes.
    counts["thread_agent_turns_deleted"] = db.execute(
        "DELETE FROM thread_turns WHERE run_id = ? AND profile_id = ? AND role = 'agent'",
        (run_id, profile_id)).rowcount
    counts["thread_turns_unlinked"] = db.execute("UPDATE thread_turns SET run_id = NULL WHERE run_id = ?",
                                                 (run_id,)).rowcount
    # Graph memory: what this run observed goes; people or channels other sources also observed stay.
    counts["graph_observations"] = GraphStore(db).drop_run(profile_id, run_id)
    counts["runs"] = db.execute("DELETE FROM runs WHERE run_id = ?", (run_id,)).rowcount
    return counts


def delete_run(db: Database, run_id: str) -> dict[str, int]:
    """Delete a run that is not being worked on. Raises LookupError if missing, ValueError if busy."""
    with db.transaction():
        row = db.query_one("SELECT profile_id, status FROM runs WHERE run_id = ?", (run_id,))
        if row is None:
            raise LookupError("No run with that ID.")
        if row["status"] in BUSY:
            raise ValueError("This run is still in progress. Cancel it, or wait for it to finish, then delete it.")
        return delete_run_rows(db, run_id, row["profile_id"])


def delete_profile(db: Database, profile_id: str) -> dict[str, int]:
    """Delete a profile with its runs, memory, team, recommendations, conversation threads and approvals. Never removes
    the last Admin and never touches another profile's data. Raises LookupError if missing, ValueError if refused."""
    with db.transaction():
        row = db.query_one("SELECT role FROM profiles WHERE profile_id = ?", (profile_id,))
        if row is None:
            raise LookupError("No profile with that ID.")
        if row["role"] == Role.ADMIN.value:
            admins = db.query_one("SELECT COUNT(*) AS n FROM profiles WHERE role = 'admin'")
            if admins is not None and int(admins["n"]) <= 1:
                raise ValueError("This is the only Admin. Make another profile an Admin first.")
        runs = db.query("SELECT run_id, status FROM runs WHERE profile_id = ?", (profile_id,))
        if any(r["status"] in BUSY for r in runs):
            raise ValueError("This profile has a run in progress. Cancel it, or wait for it to finish, first.")
        totals: dict[str, int] = {}
        for r in runs:
            for table, count in delete_run_rows(db, r["run_id"], profile_id).items():
                totals[table] = totals.get(table, 0) + count
        # Approvals this profile decided on another profile's run stay, without the link to the deleted profile.
        db.execute("UPDATE approvals SET decided_by = NULL WHERE decided_by = ?", (profile_id,))
        for table in PROFILE_TABLES:
            count = db.execute(f"DELETE FROM {table} WHERE profile_id = ?", (profile_id,)).rowcount  # noqa: S608
            totals[table] = totals.get(table, 0) + count
        keys = tuple(key.format(profile_id=profile_id) for key in PROFILE_SETTING_KEYS)
        totals["settings"] = db.execute(f"DELETE FROM settings WHERE key IN ({', '.join('?' * len(keys))})",  # noqa: S608
                                        keys).rowcount
        totals["profiles"] = db.execute("DELETE FROM profiles WHERE profile_id = ?", (profile_id,)).rowcount
        return totals
