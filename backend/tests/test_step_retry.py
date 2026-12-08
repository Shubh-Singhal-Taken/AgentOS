import pytest

from agentos.governance import Role
from agentos.orchestration.planner import PlanningError
from agentos.orchestration.states import RunStatus
from agentos.tools.base import ConnectorState, ToolError, ToolResult
from test_executor import World, s


def broken_read(*args):
    raise ToolError("not_connected", "Reconnect Discord.")


def recovery_world():
    return World([
        s("S1", "communication", "discord.read_channel", {"channel": "atlas-dev"}),
        s("S2", "communication", None, deps=["S1"]),
        s("S3", "communication", "discord.post_message", {"channel": "atlas-dev", "content": "agenda"}, ["S2"]),
        s("S4", "file_data", "files.search", {"query": "Atlas"}),
    ], handlers={"discord.read_channel": broken_read})


def test_reconnected_read_resumes_only_its_branch_and_requests_approval():
    world = recovery_world()
    world.start()
    assert world.step("S2").status == world.step("S3").status == "skipped"
    assert world.step("S4").status == "succeeded"
    world.registry.register_connector("discord", lambda: ConnectorState("discord", False, ""))
    with pytest.raises(PlanningError, match="Connect"):
        world.engine.retry_step(world.owner, world.run_id, "S1")
    world.registry.register_connector("discord", lambda: ConnectorState("discord", True, ""))
    world.registry.register("discord.read_channel", lambda *_: ToolResult([], "Read history"))
    admin = world.profiles.create("Admin", Role.ADMIN)
    run = world.engine.retry_step(admin, world.run_id, "S1")
    assert run.status is RunStatus.WAITING_FOR_APPROVAL and run.final_report is None
    assert world.step("S1").status == world.step("S2").status == "succeeded"
    assert world.pending_approval().step_key == "S3"
    assert [tool for tool, _ in world.calls] == ["files.search"]
    assert sum(event.event_type == "step.retried" for event in world.audit.list(run_id=world.run_id)) == 1


@pytest.mark.parametrize("case", ["another member", "auditor", "verification_failed", "action that failed validation",
                                  "cancelled"])
def test_unsafe_retry_is_refused(case):
    world = recovery_world()
    world.start()
    actor = world.owner
    key = "S1"
    if case in {"another member", "auditor"}:
        actor = world.profiles.create(case, Role.AUDITOR if case == "auditor" else Role.MEMBER)
    if case == "verification_failed":
        world.db.execute("""UPDATE plan_steps SET error_json='{"class":"verification_failed"}' WHERE step_key='S1'""")
    if case == "action that failed validation":  # actions retry only after reconnectable or unconfirmed failures
        key = "S3"
        world.db.execute("""UPDATE plan_steps SET status='failed', error_json='{"class":"validation"}'
                            WHERE step_key='S3'""")
    if case == "cancelled":
        world.db.execute("UPDATE runs SET status='CANCELLED' WHERE run_id=?", (world.run_id,))
    with pytest.raises(PlanningError):
        world.engine.retry_step(actor, world.run_id, key)
    assert world.step("S1").status == "failed"
