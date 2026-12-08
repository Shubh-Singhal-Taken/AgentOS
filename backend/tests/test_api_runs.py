"""HTTP API: profiles, goal submission, run access, tools, audit and LLM status. Uses a scripted generator."""
import pytest
from fastapi.testclient import TestClient

from agentos.app import PROFILE_HEADER, TOKEN_HEADER, Settings, create_app
from agentos.db import Database
from agentos.orchestration.plan import PlanDraft, PlanStepDraft
from agentos.orchestration.planner import PlanRequest
from agentos.services import AppServices

TOKEN = "t" * 64


class StaticGenerator:
    def generate(self, request: PlanRequest) -> PlanDraft:
        return PlanDraft(summary="Brief", steps=[
            PlanStepDraft(key="S1", title="Read #atlas-dev", agent="communication", tool="discord.read_channel",
                          args={"channel": "atlas-dev"}, expected_outcome="Messages"),
            PlanStepDraft(key="S2", title="Post summary", agent="communication", tool="discord.post_message",
                          args={"channel": "atlas-dev", "content": "{{S1.output}}"}, depends_on=["S1"],
                          expected_outcome="Posted"),
        ])


@pytest.fixture()
def client() -> TestClient:
    services = AppServices.create(
        Database.in_memory(),
        generator_factory=StaticGenerator,
        llm_status=lambda: {"provider": "gemini", "configured": True, "key_name": "GEMINI_API_KEY"},
    )
    return TestClient(create_app(Settings(token=TOKEN, port=0), services))


def headers(profile_id: str | None = None) -> dict[str, str]:
    result = {TOKEN_HEADER: TOKEN}
    if profile_id:
        result[PROFILE_HEADER] = profile_id
    return result


def create_profile(client: TestClient, name: str, role: str, acting: str | None = None) -> dict:
    response = client.post("/api/profiles", json={"display_name": name, "role": role}, headers=headers(acting))
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_first_profile_is_always_an_admin(client: TestClient) -> None:
    profile = create_profile(client, "Arjun", "member")

    assert profile["role"] == "admin"


def test_only_an_admin_can_add_more_profiles(client: TestClient) -> None:
    admin = create_profile(client, "Arjun", "admin")
    member = create_profile(client, "Maya", "member", acting=admin["profile_id"])

    refused = client.post("/api/profiles", json={"display_name": "Eve", "role": "admin"},
                          headers=headers(member["profile_id"]))

    assert refused.status_code == 403
    assert refused.json()["error"]["class"] == "forbidden"


def test_submitting_a_goal_returns_a_validated_plan(client: TestClient) -> None:
    admin = create_profile(client, "Arjun", "admin")

    response = client.post("/api/runs", json={"goal_text": "Summarise #atlas-dev and post it"},
                           headers=headers(admin["profile_id"]))

    assert response.status_code == 201
    run = response.json()["data"]
    assert run["status"] == "PLAN_READY"
    assert [(s["key"], s["risk_tier"], s["requires_approval"]) for s in run["steps"]] == [
        ("S1", "read", False), ("S2", "high_impact", True)]
    fetched = client.get(f"/api/runs/{run['run_id']}", headers=headers(admin["profile_id"]))
    assert fetched.json()["data"]["run_id"] == run["run_id"]


def test_goal_without_a_profile_is_rejected(client: TestClient) -> None:
    response = client.post("/api/runs", json={"goal_text": "hi"}, headers=headers())

    assert response.status_code == 401
    assert response.json()["error"]["class"] == "profile_required"


def test_empty_goal_returns_a_validation_envelope(client: TestClient) -> None:
    admin = create_profile(client, "Arjun", "admin")

    response = client.post("/api/runs", json={"goal_text": "  "}, headers=headers(admin["profile_id"]))

    assert response.status_code == 422
    assert response.json()["ok"] is False
    assert response.json()["error"]["class"] == "validation"


def test_members_cannot_open_each_others_runs_but_auditors_can(client: TestClient) -> None:
    admin = create_profile(client, "Arjun", "admin")
    maya = create_profile(client, "Maya", "member", acting=admin["profile_id"])
    dan = create_profile(client, "Daniel", "member", acting=admin["profile_id"])
    auditor = create_profile(client, "Tomás", "auditor", acting=admin["profile_id"])
    run = client.post("/api/runs", json={"goal_text": "Brief me"}, headers=headers(maya["profile_id"])).json()["data"]

    assert client.get(f"/api/runs/{run['run_id']}", headers=headers(dan["profile_id"])).status_code == 403
    assert client.get(f"/api/runs/{run['run_id']}", headers=headers(auditor["profile_id"])).status_code == 200


def test_unknown_run_is_404(client: TestClient) -> None:
    admin = create_profile(client, "Arjun", "admin")

    response = client.get(f"/api/runs/{'0' * 32}", headers=headers(admin["profile_id"]))

    assert response.status_code == 404


def test_tools_endpoint_lists_the_catalog_with_risk_tiers(client: TestClient) -> None:
    admin = create_profile(client, "Arjun", "admin")

    tools = client.get("/api/tools", headers=headers(admin["profile_id"])).json()["data"]

    by_name = {t["name"]: t for t in tools}
    assert len(tools) == 22
    assert by_name["github.create_issue"]["risk"] == "high_impact"
    assert by_name["gmail.send"]["risk"] == "high_impact"
    assert by_name["files.read"]["risk"] == "read"
    assert by_name["slack.read_channel_history"]["risk"] == "read"
    assert by_name["slack.post_message"]["risk"] == "high_impact"


def test_audit_chain_verifies_after_planning(client: TestClient) -> None:
    admin = create_profile(client, "Arjun", "admin")
    client.post("/api/runs", json={"goal_text": "Brief me"}, headers=headers(admin["profile_id"]))

    check = client.post("/api/audit/verify", headers=headers(admin["profile_id"])).json()["data"]

    assert check["verified"] is True
    assert check["events"] >= 5


def test_only_admins_and_auditors_can_verify_the_audit_chain(client: TestClient) -> None:
    admin = create_profile(client, "Arjun", "admin")
    member = create_profile(client, "Maya", "member", acting=admin["profile_id"])

    response = client.post("/api/audit/verify", headers=headers(member["profile_id"]))

    assert response.status_code == 403


def test_llm_status_reports_configuration_without_secrets(client: TestClient) -> None:
    status = client.get("/api/llm", headers=headers()).json()["data"]

    assert status["configured"] is True
    assert status["key_name"] == "GEMINI_API_KEY"
