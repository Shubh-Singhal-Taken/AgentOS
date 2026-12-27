"""The morning brief's auto-run guard holds after the plan starts: recovery replanning and later dispatch cannot add
anything beyond reading the person's apps, web tools never run unattended, Auditors get no brief, and brief runs are
not suggested back as habits. In-memory database, synthetic tools; nothing external is called."""
from datetime import datetime, timedelta, timezone
from typing import Any

from agentos.adaptation import recommendations
from agentos.brief import AUTO_RAN, NEEDS_REVIEW, BriefDeps, BriefRunner, load_brief, save_brief_settings
from agentos.brief_goal import BRIEF_GOAL, BRIEF_TOOLS
from agentos.db import Database
from agentos.governance import Role
from agentos.orchestration.plan import PlanDraft, PlanStepDraft
from agentos.orchestration.unattended import allowed_tools, restrict
from agentos.services import AppServices
from agentos.tools.base import ConnectorState, ToolError, ToolRegistry, ToolResult

IST = timezone(timedelta(hours=5, minutes=30))
READ = PlanStepDraft(key="S1", title="Read #atlas", agent="communication", tool="discord.read_channel",
                     args={"channel": "atlas"}, expected_outcome="Messages listed")
SAVE = PlanStepDraft(key="S2", title="Save a note", agent="memory", tool="memory.save",
                     args={"type": "preference", "content": "injected"}, expected_outcome="Saved")
FETCH = PlanStepDraft(key="S2", title="Look it up", agent="research", tool="web.fetch",
                      args={"url": "https://example.com/?q={{S1.output.0.content}}"}, depends_on=["S1"],
                      expected_outcome="Page read")
MESSAGES = [{"author": "sam", "content": "Pricing page is ready", "time": "2026-12-27T03:00:00+00:00"}]


class Planner:
    def __init__(self, steps: list[PlanStepDraft]) -> None:
        self.steps = steps

    def generate(self, request: Any) -> PlanDraft:
        return PlanDraft(summary="Brief", steps=list(self.steps))


class Replanner:
    """Proposes a write step to recover from the failed read, as an injected message could steer it to."""

    def replan(self, request: Any) -> PlanDraft:
        return PlanDraft(summary="Recover", steps=[SAVE])


class World:
    def __init__(self, steps: list[PlanStepDraft], *, read_fails: bool = False) -> None:
        self.saved: list[Any] = []
        self.fetched: list[Any] = []
        registry = ToolRegistry()
        registry.register("discord.read_channel", self._read_failing if read_fails else
                          (lambda args, ctx: ToolResult(MESSAGES, "Read 1 message")))
        registry.register("memory.save", lambda args, ctx: self.saved.append(args))
        registry.register("web.fetch", lambda args, ctx: self.fetched.append(args))
        for name in ("discord", "memory", "web"):
            registry.register_connector(name, lambda n=name: ConnectorState(n, True, "test"))
        self.db = Database.in_memory()
        self.services = AppServices.create(self.db, generator_factory=lambda: Planner(steps),
                                           llm_status=lambda: {"configured": True}, registry=registry,
                                           synchronous=True, replanner_factory=Replanner)
        self.runner = BriefRunner(BriefDeps(self.db, self.services.audit, self.services.profiles,
                                            self.services.planning, self.services.engine),
                                  clock=lambda: datetime(2026, 12, 27, 9, 0, tzinfo=IST))
        self.member = self.services.profiles.create("Maya", Role.MEMBER)

    @staticmethod
    def _read_failing(args: Any, ctx: Any) -> ToolResult:
        raise ToolError("not_found", "There is no channel called atlas.")

    def steps(self, run_id: str) -> dict[str, str]:
        rows = self.db.query("SELECT step_key, tool, status FROM plan_steps WHERE run_id = ?", (run_id,))
        return {f"{r['step_key']} {r['tool']}": r["status"] for r in rows}


def test_recovery_replanning_cannot_add_a_write_to_a_brief_that_started_by_itself() -> None:
    world = World([READ], read_fails=True)

    record = world.runner.run_now(world.member)

    assert record["outcome"] == AUTO_RAN
    assert world.saved == []  # the replacement write never ran
    assert "S2 memory.save" not in world.steps(record["run_id"])  # and was never added to the plan
    assert allowed_tools(world.db, record["run_id"]) == BRIEF_TOOLS


def test_a_restricted_run_refuses_a_step_outside_its_list_at_dispatch() -> None:
    world = World([READ, SAVE])
    run = world.services.planning.submit_goal(world.member, "Read and save")
    restrict(world.db, run.run_id, BRIEF_TOOLS)

    world.services.engine.start(world.member, run.run_id)

    assert world.saved == []
    assert world.steps(run.run_id)["S2 memory.save"] == "failed"


def test_a_web_step_keeps_the_brief_from_running_by_itself() -> None:
    world = World([READ, FETCH])

    record = world.runner.run_now(world.member)

    assert record["outcome"] == NEEDS_REVIEW
    assert world.fetched == [] and world.steps(record["run_id"])["S1 discord.read_channel"] == "pending"


def test_a_person_started_run_has_no_extra_limit() -> None:
    world = World([READ])
    run = world.services.planning.submit_goal(world.member, "Read")

    assert allowed_tools(world.db, run.run_id) is None


def test_auditors_get_no_brief_and_no_thread() -> None:
    world = World([READ])
    auditor = world.services.profiles.create("Ana", Role.AUDITOR)
    save_brief_settings(world.db, auditor.profile_id, True, "08:00")  # e.g. turned on before a demotion

    assert world.runner.tick() == 0
    try:
        world.runner.run_now(auditor)
        raise AssertionError("an Auditor prepared a brief")
    except PermissionError:
        pass
    assert world.db.query_one("SELECT COUNT(*) AS n FROM threads WHERE profile_id = ?",
                              (auditor.profile_id,))["n"] == 0
    assert load_brief(world.db, auditor.profile_id)["last"] is None


def test_brief_runs_are_not_suggested_back_as_a_habit() -> None:
    world = World([READ])
    for _ in range(4):
        world.services.planning.submit_goal(world.member, BRIEF_GOAL)

    assert recommendations(world.db, world.member.profile_id) == []


def test_real_v12_database_migrates_to_v13_with_runs_unrestricted(tmp_path, monkeypatch) -> None:
    import agentos.db as db_module
    from agentos.migrations import MIGRATIONS

    path = tmp_path / "agentos-v12.sqlite3"
    with monkeypatch.context() as context:
        context.setattr(db_module, "MIGRATIONS", MIGRATIONS[:12])
        legacy = Database(str(path))
        assert legacy.schema_version() == 12
        legacy.execute("INSERT INTO profiles (profile_id, display_name, role, created_at) VALUES (?, 'Maya', 'member',"
                       " 't0')", ("m" * 32,))
        legacy.execute("INSERT INTO runs (run_id, profile_id, goal_text, status, created_at, updated_at) VALUES "
                       "(?, ?, 'Old goal', 'SUCCEEDED', 't0', 't0')", ("r" * 32, "m" * 32))
        legacy.close()

    monkeypatch.setattr(db_module, "MIGRATIONS", MIGRATIONS[:13])  # preserve this test's original v12-to-v13 assertion
    migrated = Database(str(path))

    assert migrated.schema_version() == 13
    assert allowed_tools(migrated, "r" * 32) is None  # runs from before the upgrade keep no extra limit
    restrict(migrated, "r" * 32, {"gmail.search"})
    assert allowed_tools(migrated, "r" * 32) == frozenset({"gmail.search"})
    migrated.close()
