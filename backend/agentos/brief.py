"""Morning brief: once a day, at a time the person chose, AgentOS plans a fixed read-only goal in a new Home
conversation, so the day starts with what needs attention.

It is off until the person turns it on, and only profiles that can run tools get one. Its plan only runs by itself
when every step is Read tier, needs no approval and uses a tool from BRIEF_TOOLS (the auto-run guard). That list is
then stored on the run, so the executor also refuses anything else later, including steps added by recovery
replanning. Any other plan is left to review, and nothing runs. The day is marked before planning starts, so a brief
that fails is reported once instead of being retried every minute. Every brief is written to the audit log.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from agentos.audit import AuditLog
from agentos.brief_goal import BRIEF_GOAL, BRIEF_TOOLS
from agentos.db import Database, utc_now
from agentos.governance import RiskTier
from agentos.memory.threads import ThreadStore
from agentos.orchestration.executor import ExecutionEngine
from agentos.orchestration.planner import PlanningError, PlanningService, RunView
from agentos.orchestration.states import RunStatus
from agentos.orchestration.unattended import restrict
from agentos.profiles import Profile, ProfileStore

__all__ = ["AUTO_RAN", "BRIEF_GOAL", "FAILED", "NEEDS_REVIEW", "PREPARING", "BriefBusy", "BriefDeps", "BriefRunner",
           "is_read_only", "load_brief", "save_brief_settings"]

BRIEF_KEY = "brief:{profile_id}"
DEFAULT_TIME = "08:30"
TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
TICK_S = 60
PREPARING, AUTO_RAN, NEEDS_REVIEW, FAILED = "preparing", "auto_ran", "needs_review", "failed"
NOT_READ_ONLY = ("The plan has a step that does more than read your apps, so nothing ran. Review the plan in the "
                 "conversation.")
ASKED_FIRST = "AgentOS asked a question before planning. Answer it in the conversation."
QUEUED = "Other runs are using every slot, so it is queued and will start by itself."
UNEXPECTED = "Something went wrong while preparing the brief. Details are in the backend log."

log = logging.getLogger("agentos.brief")

Clock = Callable[[], datetime]


class BriefBusy(Exception):
    """A brief for this profile is already being prepared."""


def _local_now() -> datetime:
    return datetime.now().astimezone()


def _key(profile_id: str) -> str:
    return BRIEF_KEY.format(profile_id=profile_id)


def load_brief(db: Database, profile_id: str) -> dict[str, Any]:
    """{enabled, time, last}: last is the most recent brief ({date, run_id, thread_id, outcome, note, at, trigger})."""
    row = db.query_one("SELECT value_json FROM settings WHERE key = ?", (_key(profile_id),))
    value = json.loads(row["value_json"]) if row else {}
    value = value if isinstance(value, dict) else {}
    time = value.get("time") if isinstance(value.get("time"), str) and TIME_PATTERN.match(value["time"]) else None
    last = value.get("last") if isinstance(value.get("last"), dict) else None
    return {"enabled": value.get("enabled") is True, "time": time or DEFAULT_TIME, "last": last}


def _update(db: Database, profile_id: str, **changes: Any) -> dict[str, Any]:
    """Read, change and write the brief row in one transaction, so a settings change and a brief never overwrite
    each other."""
    with db.transaction():
        value = {**load_brief(db, profile_id), **changes}
        db.execute("INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET"
                   " value_json = excluded.value_json, updated_at = excluded.updated_at",
                   (_key(profile_id), json.dumps(value), utc_now()))
    return value


def save_brief_settings(db: Database, profile_id: str, enabled: bool, time: str) -> dict[str, Any]:
    if not TIME_PATTERN.match(time):
        raise ValueError("Set the brief time as HH:MM, from 00:00 to 23:59.")
    _update(db, profile_id, enabled=enabled, time=time)
    return load_brief(db, profile_id)


def is_read_only(run: RunView) -> bool:
    """The auto-run guard: a plan with steps, each a writing step or a Read-tier BRIEF_TOOLS read needing no approval."""
    return bool(run.steps) and all(
        s.tool is None or (s.tool in BRIEF_TOOLS and s.risk_tier == RiskTier.READ.value and not s.requires_approval)
        for s in run.steps)


@dataclass(frozen=True)
class BriefDeps:
    db: Database
    audit: AuditLog
    profiles: ProfileStore
    planning: PlanningService
    engine: ExecutionEngine


class BriefRunner:
    def __init__(self, deps: BriefDeps, clock: Clock = _local_now, background: bool = False) -> None:
        self.deps = deps
        self.clock = clock
        self.background = background  # "Prepare now" returns at once and prepares on a thread
        self._lock = threading.Lock()  # one brief is prepared at a time
        self._preparing: set[str] = set()  # profiles with a brief being prepared or about to be
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def due(self, profile_id: str, now: datetime) -> bool:
        brief = load_brief(self.deps.db, profile_id)
        last_date = (brief["last"] or {}).get("date")
        return brief["enabled"] and now.strftime("%H:%M") >= brief["time"] and last_date != now.date().isoformat()

    def run_now(self, profile: Profile) -> dict[str, Any]:
        """Prepare a brief now, whatever the schedule says. In the background mode this returns the "preparing" record
        at once. Raises BriefBusy when one is already being prepared, PermissionError when the role cannot run tools."""
        if not profile.role.can_run_tools:
            raise PermissionError("Auditors can read briefs but cannot prepare them.")
        with self._lock:
            if profile.profile_id in self._preparing:
                raise BriefBusy("A brief is already being prepared.")
            self._preparing.add(profile.profile_id)
        if not self.background:
            return self._prepare_guarded(profile.profile_id, "manual")
        record = self._mark(profile.profile_id, "manual")
        threading.Thread(target=self._prepare_guarded, args=(profile.profile_id, "manual", record),
                         name="agentos-brief-now", daemon=True).start()
        return record

    def tick(self) -> int:
        """Prepare every brief that is due, one profile at a time. Returns how many were prepared."""
        now, prepared = self.clock(), 0
        for profile in self.deps.profiles.list():
            if not profile.role.can_run_tools:
                continue
            with self._lock:
                if profile.profile_id in self._preparing or not self.due(profile.profile_id, now):
                    continue
                self._preparing.add(profile.profile_id)
            self._prepare_guarded(profile.profile_id, "schedule")
            prepared += 1
        return prepared

    def _mark(self, profile_id: str, trigger: str) -> dict[str, Any]:
        """Record today's brief as being prepared, before anything slow happens."""
        record = {"date": self.clock().date().isoformat(), "run_id": None, "thread_id": None, "outcome": PREPARING,
                  "note": "", "at": utc_now(), "trigger": trigger}
        _update(self.deps.db, profile_id, last=record)
        return record

    def _prepare_guarded(self, profile_id: str, trigger: str, record: dict[str, Any] | None = None) -> dict[str, Any]:
        """Prepare one brief. Every path ends with a final record and an audit event; errors never stop the caller."""
        try:
            profile = self.deps.profiles.get(profile_id)  # again: it may have been deleted or demoted meanwhile
            if profile is None or (record is None and not profile.role.can_run_tools):
                return record or {}
            record = record or self._mark(profile_id, trigger)
            if not profile.role.can_run_tools:
                record = {**record, "outcome": FAILED, "note": "Auditors cannot prepare briefs."}
            else:
                try:
                    record = {**record, **self._prepare(profile, record)}
                except Exception:
                    log.exception("Preparing the morning brief failed.")
                    record = {**record, "outcome": FAILED, "note": UNEXPECTED}
            if self.deps.profiles.get(profile_id) is not None:
                _update(self.deps.db, profile_id, last=record)
            self.deps.audit.append("brief.prepared", actor="system:brief", profile_id=profile_id,
                                   run_id=record["run_id"], payload={"outcome": record["outcome"], "trigger": trigger})
            return record
        finally:
            with self._lock:
                self._preparing.discard(profile_id)

    def _prepare(self, profile: Profile, record: dict[str, Any]) -> dict[str, Any]:
        store = ThreadStore(self.deps.db)
        thread = store.create(profile.profile_id, "home", f"Morning brief · {self.clock():%a %d %b}")
        result: dict[str, Any] = {"thread_id": thread.thread_id}

        def link_turn(run_id: str) -> None:
            store.append(profile.profile_id, thread.thread_id, "user", BRIEF_GOAL, run_id=run_id)

        try:
            run = self.deps.planning.submit_goal(profile, BRIEF_GOAL, on_created=link_turn)
        except PlanningError as exc:
            return {**result, "outcome": FAILED, "note": exc.message}
        return {**result, "run_id": run.run_id, **self._settle(profile, run)}

    def _settle(self, profile: Profile, run: RunView) -> dict[str, str]:
        if run.status is RunStatus.CLARIFYING:
            return {"outcome": NEEDS_REVIEW, "note": ASKED_FIRST}
        if run.status is not RunStatus.PLAN_READY:
            return {"outcome": FAILED, "note": run.errors[0] if run.errors else "The brief could not be planned."}
        if not is_read_only(run):
            return {"outcome": NEEDS_REVIEW, "note": NOT_READ_ONLY}
        restrict(self.deps.db, run.run_id, BRIEF_TOOLS)  # stored before it starts: replans cannot widen it
        try:
            started = self.deps.engine.start(profile, run.run_id)
        except PlanningError as exc:  # e.g. an app in the plan is not connected: the plan stays ready to run later
            return {"outcome": NEEDS_REVIEW, "note": exc.message}
        return {"outcome": AUTO_RAN, "note": QUEUED if started.status is RunStatus.QUEUED else ""}

    def start(self) -> None:
        if self._thread is not None:
            return

        def loop() -> None:
            while not self._stop.wait(TICK_S):
                try:
                    self.tick()
                except Exception:  # the scheduler must keep going; the next tick tries again
                    log.exception("The morning brief scheduler hit an error.")

        self._thread = threading.Thread(target=loop, name="agentos-brief", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
