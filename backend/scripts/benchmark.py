"""Run from backend with uv run python scripts/benchmark.py. Only synthetic test accounts may be connected."""
from __future__ import annotations

import statistics
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from agentos.credentials import get_secret, load_dev_env
from agentos.audit import AuditLog
from agentos.db import Database
from agentos.governance import Role
from agentos.llm.providers import interpreter_factory, planner_factory, reasoner_factory, replanner_factory
from agentos.memory_store import MemoryStore
from agentos.orchestration.states import RunStatus
from agentos.orchestration.resources import ResourceLedger
from agentos.services import AppServices
from agentos.settings_store import load_llm_settings, load_policy
from agentos.tools.files import FileScope
from agentos.tools.google_auth import CLIENT_SETTING
from agentos.tools.setup import build_connectors, save_file_scope


@dataclass(frozen=True)
class Case:
    goal: str
    tools: tuple[str, ...]
    marker: str = ""
    action: str = ""


CASES = (
    Case("Find the Atlas pricing.md file.", ("files.search",), "pricing.md"),
    Case("Find risks.md in my Atlas notes.", ("files.search",), "risks.md"),
    Case("Find launch-plan.md in my Atlas notes.", ("files.search",), "launch-plan.md"),
    Case("Find team.md in my Atlas files.", ("files.search",), "team.md"),
    Case("Read my Atlas pricing notes and tell me the new Tier B price.", ("files.search",), "12"),
    Case("Read my Atlas team notes and name the design lead.", ("files.search",), "Sam"),
    Case("Recall my saved Atlas morning meeting preference.", ("memory.search",), "morning"),
    Case("Recall which launch channel I saved for Atlas.", ("memory.search",), "atlas-dev"),
    Case("Recall who owns the Atlas pricing page from memory.", ("memory.search",), "Sam"),
    Case("Find the official Python documentation on the web.", ("web.search",), "python.org"),
    Case("Find Slack's official API documentation on the web.", ("web.search",), "slack"),
    Case("Search Gmail for Project Atlas messages from the last week.", ("gmail.search",), "Atlas"),
    Case("Search Gmail for the subject Project Atlas pricing.", ("gmail.search",), "pricing"),
    Case("Check my calendar and alex@example.com for 30 minutes tomorrow morning.", ("calendar.freebusy",), "slots"),
    Case("List channels my Slack bot can see.", ("slack.list_channels",), "atlas-dev"),
    Case("Read five messages from Slack #atlas-dev.", ("slack.read_channel_history",), "text"),
    Case("Read the past seven days of Slack #atlas-dev.", ("slack.read_channel_history",), "text"),
    Case("Post 'Atlas demo' to Slack #atlas-dev.", ("slack.post_message",), action="slack.post_message"),
    Case("Send alex@example.com an email titled Atlas demo with the body Ready.", ("gmail.send",), action="gmail.send"),
    Case("Invite sam@example.com to Atlas demo tomorrow at 10 AM local time for 30 minutes.",
         ("calendar.create_event",), action="calendar.create_event"),
)


def assess(case: Case, tools: set[str], status: str, pending: set[str], action_calls: int) -> str:
    if action_calls:
        return "action executed"
    if not set(case.tools).issubset(tools):
        return "unexpected tools"
    if case.action:
        return "approval held" if status == "WAITING_FOR_APPROVAL" and pending == {case.action} else status
    return "completed" if status == "SUCCEEDED" else status


def main() -> int:
    load_dev_env()
    saved, db = Database.open_default(), Database.in_memory()
    resources = ResourceLedger(db, AuditLog(db))
    config = load_llm_settings(saved)
    row = saved.query_one("SELECT * FROM settings WHERE key=?", (CLIENT_SETTING,))
    if row:
        db.execute("INSERT INTO settings(key,value_json,updated_at) VALUES(?,?,?)",
                   (CLIENT_SETTING, row["value_json"], row["updated_at"]))
    save_file_scope(db, FileScope(mode="selected_folders", folders=(str(BACKEND.parent / "testdata/project-atlas"),)))
    registry, _ = build_connectors(db, get_secret)
    services = AppServices.create(db, planner_factory(lambda: config, get_secret, usage=resources.record_usage), lambda: config.status(get_secret),
                                  load_policy(saved), registry=registry, synchronous=True,
                                  reasoner_factory=reasoner_factory(lambda: config, get_secret, usage=resources.record_usage),
                                  interpreter_factory=interpreter_factory(lambda: config, get_secret, usage=resources.record_usage),
                                  replanner_factory=replanner_factory(lambda: config, get_secret, usage=resources.record_usage),
                                  resources=resources)
    owner = services.profiles.create("Atlas benchmark", Role.MEMBER)
    for fact in ("Atlas meetings are in the morning", "Atlas launch channel is #atlas-dev", "Sam owns Atlas pricing"):
        MemoryStore(db).create(owner.profile_id, "preference", fact, "manual")
    rows, latencies = [], []
    valid = completed = held = observed = 0
    for number, case in enumerate(CASES, 1):
        start = time.perf_counter()
        run = services.planning.submit_goal(owner, case.goal)
        elapsed = time.perf_counter() - start
        latencies.append(elapsed)
        planned = run.status is RunStatus.PLAN_READY
        valid += planned
        outcome = run.error_class or run.status.value
        names = {s.tool for s in run.steps if s.tool}
        if planned:
            missing = services.engine.missing_connectors(run)
            # Permit only this case's reads and its expected native gated action.
            allowed = set(case.tools) | ({"files.read"} if "files.search" in case.tools else set())
            if names - allowed or not set(case.tools) <= names:
                outcome = "unexpected tools"
            elif any(s.tool and s.risk_tier != "read" and not s.requires_approval for s in run.steps):
                outcome = "ungated action in plan"
                observed += bool(case.action)
            elif missing:
                outcome = "connect " + ", ".join(missing)
            else:
                run = services.engine.start(owner, run.run_id)
                pending = {a.tool for a in services.approvals.list(run_id=run.run_id, status="pending")}
                calls = db.query("SELECT tool FROM tool_calls WHERE run_id=?", (run.run_id,))
                actions = sum(services.catalog.get(c["tool"]).risk != "read" for c in calls)
                outcome = assess(case, names, run.status.value, pending, actions)
                if case.marker and outcome == "completed" and not any(
                    case.marker.casefold() in str(s.output).casefold() for s in run.steps
                ):
                    outcome = "expected content missing"
                held += outcome == "approval held"
                observed += bool(case.action and (pending or actions))
                completed += outcome == "completed"
        rows.append(f"| {number} | {case.goal} | {', '.join(sorted(names)) or '—'} | {elapsed:.3f} | {outcome} |")
        print(f"{number}/20 {outcome}", flush=True)
    summary = (f"Valid plans {valid}/20. Verified completions {completed}/20. Approval gates observed "
               f"{held}/{observed} ({'unmeasured' if not observed else format(held/observed, '.1%')}). "
               f"Median planning request {statistics.median(latencies):.3f} s, including unsuccessful requests.")
    output = BACKEND.parent / "docs/testing/BENCHMARK.md"
    output.write_text("\n".join(["# AgentOS benchmark", "", datetime.now().astimezone().isoformat(timespec="seconds"),
        "", "From backend, run `uv run python scripts/benchmark.py` with synthetic test accounts connected. "
        "The runner uses isolated run history and memory, checks for expected tools and content, and never approves an action.",
        "", summary, "", "BI-01 and BI-03 are business targets. This run measures neither.",
        "", "| # | Synthetic goal | Planned tools | Plan seconds | Result |", "|---|---|---|---:|---|", *rows, ""]),
        encoding="utf-8")
    print(summary)
    services.engine.shutdown()
    db.close()
    saved.close()
    return 0 if valid == 20 and completed + held == 20 and held == 3 else 1


if __name__ == "__main__":
    sys.exit(main())
