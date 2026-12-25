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
from agentos.similarity import Similarity

Rating = Literal["up", "down"]
RECOMMEND_AFTER = 3  # runs of the same goal before it is suggested
MAX_RECOMMENDATIONS = 5
MAX_HIDDEN_SCAN = 20  # extra candidates read so dismissed goals do not leave the list empty
MAX_RECENT_RUNS = 100  # runs compared when looking for recurring goals or a plan that worked before
SEMANTIC_GOAL_SIMILARITY = 0.85
KEYWORD_GOAL_OVERLAP = 0.6
MAX_OUTLINE_STEPS = 8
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


def _goal_similarity(db: Database) -> Similarity:
    return Similarity(db.embedder, semantic_threshold=SEMANTIC_GOAL_SIMILARITY, keyword_threshold=KEYWORD_GOAL_OVERLAP)


def recommendations(db: Database, profile_id: str) -> list[dict[str, Any]]:
    """Goals this profile keeps asking for in similar words (semantic match with the local model, word overlap
    without it), run at least RECOMMEND_AFTER times, most recent first, minus those it dismissed or snoozed."""
    rows = db.query("SELECT goal_text, created_at FROM runs WHERE profile_id = ? ORDER BY created_at DESC LIMIT ?",
                    (profile_id, MAX_RECENT_RUNS))
    similarity = _goal_similarity(db)
    groups: list[dict[str, Any]] = []  # newest first: the first goal of a group is its newest wording
    for row in rows:
        group = next((g for g in groups if similarity.alike(g["goal_text"], row["goal_text"])), None)
        if group is None:
            groups.append({"goal_text": row["goal_text"], "keys": {goal_key(row["goal_text"])}, "runs": 1,
                           "last_at": row["created_at"]})
        else:
            group["runs"] += 1
            group["keys"].add(goal_key(row["goal_text"]))
    hidden = _hidden(db, profile_id, utc_now())
    shown = [{"goal_text": g["goal_text"], "goal_key": goal_key(g["goal_text"]), "runs": g["runs"],
              "last_at": g["last_at"], "matched_by": "meaning" if similarity.semantic else "words"}
             for g in groups if g["runs"] >= RECOMMEND_AFTER and not (g["keys"] & hidden)]
    return shown[:MAX_RECOMMENDATIONS]


def similar_successful_plan(db: Database, profile_id: str, goal: str) -> tuple[str, str] | None:
    """(run_id, outline) of this profile's most recent SUCCEEDED run whose goal is similar to this one, so the
    planner can reuse a structure that worked. The outline lists tools and step titles only, never outputs."""
    rows = db.query("SELECT run_id, goal_text FROM runs WHERE profile_id = ? AND status = 'SUCCEEDED' "
                    "ORDER BY created_at DESC LIMIT ?", (profile_id, MAX_RECENT_RUNS))
    similarity = _goal_similarity(db)
    match = next((r for r in rows if similarity.alike(r["goal_text"], goal)), None)
    if match is None:
        return None
    steps = db.query("SELECT step_key, title, tool FROM plan_steps WHERE run_id = ? AND superseded_by IS NULL "
                     "ORDER BY ordinal", (match["run_id"],))
    if not steps:
        return None
    outline = " → ".join(f"{s['step_key']} {s['tool'] or 'writing'} ({s['title']})" for s in steps[:MAX_OUTLINE_STEPS])
    return match["run_id"], f"A similar earlier goal “{match['goal_text'][:120]}” succeeded with: {outline}"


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
