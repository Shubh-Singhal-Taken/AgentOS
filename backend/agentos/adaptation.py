"""Adaptation: run feedback becomes memory that the planner recalls for similar goals, and goals a profile runs again
and again are offered as one-click recommendations (which only plan; nothing runs until the person runs the plan).

A feedback item's source is "feedback:<run id>:<up|down>", so the rating never has to be parsed out of its text and
the item stays linked to its run even if the person edits it on the Memory screen.
"""
from __future__ import annotations

import hashlib
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from agentos.brief_goal import BRIEF_GOAL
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
PATTERN_SHARE = 0.6  # share of a goal's runs that must fall on the same weekday (or part of day) to call it usual
PATTERN_MIN_RUNS = 2
PARTS_OF_DAY = (("morning", 5, 12), ("afternoon", 12, 17), ("evening", 17, 22))  # local hours; the rest is night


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


def _part_of_day(moment: datetime) -> str:
    hour = moment.hour
    return next((name for name, start, end in PARTS_OF_DAY if start <= hour < end), "night")


def _usual(values: list[str]) -> str | None:
    """The value most runs share, if at least PATTERN_SHARE of them (and PATTERN_MIN_RUNS) do."""
    if not values:
        return None
    value, count = Counter(values).most_common(1)[0]
    return value if count >= PATTERN_MIN_RUNS and count / len(values) >= PATTERN_SHARE else None


def time_pattern(created_at: list[str], now: datetime, *, local_zone: bool = False) -> dict[str, Any]:
    """When a recurring goal is usually run, in the time zone of `now` (or, with local_zone, the machine's zone as it
    was on each run's date, so daylight saving does not shift past runs): a weekday and a part of the day, each only if
    most runs agree. It is due now when today and this part of the day match and it has not run yet today."""
    moments = [datetime.fromisoformat(ts.replace("Z", "+00:00")) for ts in created_at]
    local = [m.astimezone() if local_zone else m.astimezone(now.tzinfo) for m in moments]
    weekday = _usual([moment.strftime("%A") for moment in local])
    part = _usual([_part_of_day(moment) for moment in local])
    ran_today = any(moment.date() == now.date() for moment in local)
    matches = (weekday is None or weekday == now.strftime("%A")) and (part is None or part == _part_of_day(now))
    due = (weekday is not None or part is not None) and matches and not ran_today
    when = " ".join(w for w in (f"on {weekday}s" if weekday else "", f"in the {part}" if part else "") if w)
    return {"weekday": weekday, "part_of_day": part, "due_now": due,
            "reason": f"You usually run this {when}." if when else ""}


def recommendations(db: Database, profile_id: str, now: datetime | None = None) -> list[dict[str, Any]]:
    """Goals this profile keeps asking for in similar words (semantic match with the local model, word overlap
    without it), run at least RECOMMEND_AFTER times, minus those it dismissed or snoozed. Goals whose usual time is
    now come first; the rest stay most recent first. `now` defaults to the machine's local time."""
    local_zone = now is None  # the machine's zone, with its own daylight-saving rules for each past run
    now = now or datetime.now().astimezone()
    rows = db.query("SELECT goal_text, created_at FROM runs WHERE profile_id = ? AND goal_text != ? "
                    "ORDER BY created_at DESC LIMIT ?", (profile_id, BRIEF_GOAL, MAX_RECENT_RUNS))  # briefs come by themselves
    similarity = _goal_similarity(db)
    groups: list[dict[str, Any]] = []  # newest first: the first goal of a group is its newest wording
    for row in rows:
        group = next((g for g in groups if similarity.alike(g["goal_text"], row["goal_text"])), None)
        if group is None:
            groups.append({"goal_text": row["goal_text"], "keys": {goal_key(row["goal_text"])},
                           "times": [row["created_at"]]})
        else:
            group["times"].append(row["created_at"])
            group["keys"].add(goal_key(row["goal_text"]))
    hidden = _hidden(db, profile_id, utc_now())
    shown = [{"goal_text": g["goal_text"], "goal_key": goal_key(g["goal_text"]), "runs": len(g["times"]),
              "last_at": g["times"][0], "matched_by": "meaning" if similarity.semantic else "words",
              "pattern": time_pattern(g["times"], now, local_zone=local_zone)}
             for g in groups if len(g["times"]) >= RECOMMEND_AFTER and not (g["keys"] & hidden)]
    shown.sort(key=lambda r: not r["pattern"]["due_now"])  # stable: due goals first, recency kept within each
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
