"""Live check: runs one goal through the real AI model and the real connectors, end to end.

Usage, from backend/:
    uv run python scripts/live_check.py                       # default goal on testdata/project-atlas
    uv run python scripts/live_check.py "your goal" --folder "D:\\some\\folder"

- Uses a throwaway database in %TEMP%; your real AgentOS data is never touched.
- The file connector is limited to --folder (default: the synthetic Project Atlas notes in testdata/).
- Read and write steps run. A high-impact step (send, post, invite, delete) stops at its approval request:
  this script never approves anything, so nothing is ever sent from here. Approve in the app instead.
- Keys come from backend/.env or Windows Credential Manager and are never printed.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import textwrap
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from agentos.credentials import get_secret, load_dev_env  # noqa: E402
from agentos.audit import AuditLog  # noqa: E402
from agentos.db import Database  # noqa: E402
from agentos.governance import Role  # noqa: E402
from agentos.llm.providers import LlmSettings, interpreter_factory, planner_factory, reasoner_factory, replanner_factory  # noqa: E402
from agentos.orchestration.states import RunStatus  # noqa: E402
from agentos.orchestration.resources import ResourceLedger  # noqa: E402
from agentos.services import AppServices  # noqa: E402
from agentos.tools.files import FileScope  # noqa: E402
from agentos.tools.setup import build_registry, save_file_scope  # noqa: E402

DEFAULT_FOLDER = BACKEND.parent / "testdata" / "project-atlas"
DEFAULT_GOAL = ("Read my Project Atlas Q3 notes and the team facts in my files, then write me a short brief: the "
                "pricing change, the top three risks, and who owns what before the launch.")
PREVIEW_CHARS = 1500
ARGS_PREVIEW_CHARS = 300


def show(text: str, indent: int = 4) -> None:
    sys.stdout.write(textwrap.indent(text, " " * indent) + "\n")


def build(folder: Path) -> AppServices:
    db = Database(str(Path(tempfile.mkdtemp(prefix="agentos-live-")) / "live.sqlite3"))
    save_file_scope(db, FileScope(mode="selected_folders", folders=(str(folder),)))
    resources = ResourceLedger(db, AuditLog(db))
    return AppServices.create(
        db,
        planner_factory(LlmSettings.from_env, get_secret, usage=resources.record_usage),
        lambda: LlmSettings.from_env().status(get_secret),
        registry=build_registry(db, get_secret),
        reasoner_factory=reasoner_factory(LlmSettings.from_env, get_secret, usage=resources.record_usage),
        interpreter_factory=interpreter_factory(LlmSettings.from_env, get_secret, usage=resources.record_usage),
        replanner_factory=replanner_factory(LlmSettings.from_env, get_secret, usage=resources.record_usage),
        resources=resources,
        synchronous=True,
    )


def report(services: AppServices, run_id: str) -> int:
    run = services.planning.get_run(run_id)
    if run is None:
        return 1
    sys.stdout.write(f"\nRun status: {run.status}\n")
    for step in run.steps:
        show(f"{step.key} [{step.status}] {step.title}  ({step.tool or 'reasoning'})")
        if step.error:
            show(f"error: {step.error['message']}", 8)
        elif step.summary:
            show(step.summary, 8)
        if step.verification:
            show(f"checked: {step.verification}", 8)
    for approval in services.approvals.list(status="pending", run_id=run_id):
        show(f"WAITING FOR APPROVAL ({approval.tool}): {str(approval.payload['args'])[:PREVIEW_CHARS]}")
        show("Not approved: this script never approves. Approve it in the app to run it.")
    if run.final_report:
        sys.stdout.write(f"\nFinal report: {run.final_report['headline']}\n")
        for result in run.final_report["results"]:
            show(f"{result['key']} {result['title']}:\n{result['text'][:PREVIEW_CHARS]}")
    check = services.audit.verify()
    sys.stdout.write(f"\nAudit chain: {'verified' if check.verified else 'BROKEN'} ({check.events} events)\n")
    return 0 if run.status in (RunStatus.SUCCEEDED, RunStatus.WAITING_FOR_APPROVAL) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("goal", nargs="?", default=DEFAULT_GOAL)
    parser.add_argument("--folder", type=Path, default=DEFAULT_FOLDER)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]  # Windows consoles

    load_dev_env()
    services = build(args.folder.resolve())
    status = services.llm_status()
    sys.stdout.write(f"Model: {status['label']} · {status['model']} (ready: {status['configured']})\n")
    connectors = ", ".join(f"{c.name}={'ready' if c.ready else 'no'}" for c in services.registry.connector_states())
    sys.stdout.write(f"Connectors: {connectors}\nFolder: {args.folder}\nGoal: {args.goal}\n\nPlanning...\n")
    owner = services.profiles.create("Live Check", Role.ADMIN)

    started = time.perf_counter()
    run = services.planning.submit_goal(owner, args.goal)
    sys.stdout.write(f"Planned in {time.perf_counter() - started:.1f} s: {run.status}\n")
    if run.status is not RunStatus.PLAN_READY:
        sys.stdout.write(f"Stopped before running: {run.clarifying_question or '; '.join(run.errors)}\n")
        return 1
    sys.stdout.write(f"Plan: {run.summary}\n")
    for step in run.steps:
        deps = f" (after {', '.join(step.depends_on)})" if step.depends_on else ""
        show(f"{step.key} {step.agent:<13} {step.tool or 'reasoning':<22} {step.risk_tier:<11} {step.title}{deps}")
        if step.args:
            show(f"args: {json.dumps(step.args, ensure_ascii=False)[:ARGS_PREVIEW_CHARS]}", 8)
    missing = services.engine.missing_connectors(run)
    if missing:
        sys.stdout.write(f"Cannot run yet: connect {', '.join(missing)} first.\n")
        return 1

    started = time.perf_counter()
    services.engine.start(owner, run.run_id)
    sys.stdout.write(f"\nExecuted in {time.perf_counter() - started:.1f} s\n")
    return report(services, run.run_id)


if __name__ == "__main__":
    sys.exit(main())
