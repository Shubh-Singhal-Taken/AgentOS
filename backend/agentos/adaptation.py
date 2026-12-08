"""Adaptation: run feedback becomes memory that the planner recalls for similar goals, and goals a profile runs again
and again are offered as one-click recommendations (which only plan; nothing runs until the person runs the plan).

A feedback item's source is "feedback:<run id>:<up|down>", so the rating never has to be parsed out of its text and
the item stays linked to its run even if the person edits it on the Memory screen.
"""
from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from agentos.db import Database, utc_now
from agentos.memory_store import MemoryItem, MemoryStore

Rating = Literal["up", "down"]
RECOMMEND_AFTER = 3  # runs of the same goal before it is suggested
MAX_RECOMMENDATIONS = 5
MAX_HIDDEN_SCAN = 20  # extra candidates read so dismissed goals do not leave the list empty
MAX_NOTE = 500
MAX_GOAL_IN_FEEDBACK = 300
RATING_TEXT: dict[str, str] = {"up": "helpful", "down": "not helpful"}
RATINGS = ("up", "down")


def _prefix(goal: str, rating: Rating) -> str:
    return f"Feedback on the goal “{goal[:MAX_GOAL_IN_FEEDBACK]}”: the result was {RATING_TEXT[rating]}."


def feedback_text(goal: str, rating: Rating, note: str) -> str:
    text = _prefix(goal, rating)
    return f"{text} {note.strip()}" if note.strip() else text


def _source(run_id: str, rating: Rating) -> str:
    return f"feedback:{run_id}:{rating}"


def _feedback_row(db: Database, profile_id: str, run_id: str) -> Any:
    return db.query_one("SELECT item_id, content, source FROM memory_items WHERE profile_id = ? AND source IN (?, ?)",
                        (profile_id, _source(run_id, "up"), _source(run_id, "down")))


def record_feedback(db: Database, profile_id: str, run_id: str, goal: str, rating: Rating, note: str) -> MemoryItem:
    """Save (or replace) this run's feedback as a memory item, so similar goals recall it when they are planned."""
    store = MemoryStore(db)
    existing = _feedback_row(db, profile_id, run_id)
    if existing is not None:
        store.delete(profile_id, existing["item_id"])  # replaced, not edited: the source carries the new rating
    return store.create(profile_id, "feedback", feedback_text(goal, rating, note), _source(run_id, rating))


def run_feedback(db: Database, profile_id: str, run_id: str, goal: str) -> dict[str, str] | None:
    """The rating and note saved for a run, or None. The note is empty if the text was edited on the Memory screen."""
    row = _feedback_row(db, profile_id, run_id)
    if row is None:
        return None
    rating: Rating = "up" if row["source"].endswith(":up") else "down"
    prefix = _prefix(goal, rating)
    note = row["content"][len(prefix):].strip() if row["content"].startswith(prefix) else ""
    return {"rating": rating, "note": note}


def goal_key(goal: str) -> str:
    """A hash of the normalised goal: dismissals and snoozes are kept without copying the goal text."""
    return hashlib.sha256(" ".join(goal.lower().split()).encode()).hexdigest()[:32]


def _hidden(db: Database, profile_id: str, now: str) -> set[str]:
    rows = db.query("SELECT goal_key FROM recommendation_states WHERE profile_id = ? AND (state = 'dismissed' OR "
                    "(state = 'snoozed' AND snoozed_until > ?))", (profile_id, now))
    return {r["goal_key"] for r in rows}


def recommendations(db: Database, profile_id: str) -> list[dict[str, Any]]:
    """Goals this profile has run at least RECOMMEND_AFTER times, most recent first, minus those it dismissed or
    snoozed."""
    rows = db.query(
        "SELECT goal_text, COUNT(*) AS runs, MAX(created_at) AS last_at FROM runs WHERE profile_id = ?"
        " GROUP BY lower(trim(goal_text)) HAVING COUNT(*) >= ? ORDER BY last_at DESC LIMIT ?",
        (profile_id, RECOMMEND_AFTER, MAX_RECOMMENDATIONS + MAX_HIDDEN_SCAN))
    hidden = _hidden(db, profile_id, utc_now())
    shown = [{"goal_text": r["goal_text"], "goal_key": goal_key(r["goal_text"]), "runs": int(r["runs"]),
              "last_at": r["last_at"]} for r in rows if goal_key(r["goal_text"]) not in hidden]
    return shown[:MAX_RECOMMENDATIONS]


def _set_state(db: Database, profile_id: str, key: str, state: str, until: str | None) -> None:
    db.execute("INSERT INTO recommendation_states (profile_id, goal_key, state, snoozed_until, updated_at)"
               " VALUES (?, ?, ?, ?, ?) ON CONFLICT(profile_id, goal_key) DO UPDATE SET state = excluded.state,"
               " snoozed_until = excluded.snoozed_until, updated_at = excluded.updated_at",
               (profile_id, key, state, until, utc_now()))


def dismiss(db: Database, profile_id: str, key: str) -> None:
    _set_state(db, profile_id, key, "dismissed", None)


def snooze(db: Database, profile_id: str, key: str, days: int) -> str:
    until = (datetime.now(UTC) + timedelta(days=days)).isoformat(timespec="seconds")
    _set_state(db, profile_id, key, "snoozed", until)
    return until
