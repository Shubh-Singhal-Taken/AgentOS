"""REST routes under /api. Every response uses the envelope {ok, data} or {ok: false, error: {class, message}}.

The acting profile arrives in the X-AgentOS-Profile header, which the Electron main process forwards.
"""
from __future__ import annotations

import hmac
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agentos.governance import Role
from agentos.memory.threads import MAX_CHIPS, ChipKind, ContextChip, ThreadStore, Turn, audit_turn, checked_turn
from agentos.orchestration.approvals import ApprovalError, ApprovalView
from agentos.orchestration.plan import STEP_KEY_PATTERN
from agentos.orchestration.planner import PlanningError, RunView
from agentos.privacy import delete_run
from agentos.profiles import Profile
from agentos.services import AppServices
from agentos.tools.base import ToolError
from agentos.tools.discord import KEY_NAME as DISCORD_KEY
from agentos.tools.github import KEY_NAME as GITHUB_KEY
from agentos.tools.google_auth import SCOPE_LABELS
from agentos.tools.setup import Connections
from agentos.tools.slack import KEY_NAME as SLACK_KEY
from agentos.tools.slack import SCOPE_LABELS as SLACK_SCOPE_LABELS
from agentos.tools.slack import forget_workspace, remember_workspace, token_problem

PROFILE_HEADER = "x-agentos-profile"
# Set only by the Electron main process, after the person confirms the action in a native dialog. Its value must be
# the payload hash being approved, so a confirmation cannot be reused for a different action.
CONFIRM_HEADER = "x-agentos-confirmed"
RUN_ID_PATTERN = r"^[0-9a-f]{32}$"
HASH_PATTERN = r"^[0-9a-f]{64}$"
MAX_AUDIT_LIMIT = 500
# Raw captured text accepted per chip. All of it is scanned for secrets; only a short excerpt is ever stored. Four chips
# of this size plus the goal stay well under the 64 KB request bodies the Electron IPC accepts.
MAX_CAPTURE_CHARS = 8_000

PLANNING_STATUS = {"validation": 422, "forbidden": 403, "conflict": 409, "not_found": 404, "not_connected": 409,
                   "policy_denied": 403}
APPROVAL_STATUS = {"validation": 422, "forbidden": 403, "conflict": 409, "not_found": 404, "expired": 409,
                   "confirmation_required": 428}


class ApiError(Exception):
    def __init__(self, status: int, error_class: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.error_class = error_class
        self.message = message

    @classmethod
    def from_planning(cls, error: PlanningError) -> ApiError:
        return cls(PLANNING_STATUS.get(error.error_class, 400), error.error_class, error.message)

    @classmethod
    def from_approval(cls, error: ApprovalError) -> ApiError:
        return cls(APPROVAL_STATUS.get(error.error_class, 400), error.error_class, error.message)


def ok(data: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(status_code=status, content={"ok": True, "data": data})


def get_services(request: Request) -> AppServices:
    return request.app.state.services


Services = Annotated[AppServices, Depends(get_services)]


def optional_profile(request: Request, services: Services) -> Profile | None:
    profile_id = request.headers.get(PROFILE_HEADER, "")
    return services.profiles.get(profile_id) if profile_id else None


def current_profile(profile: Annotated[Profile | None, Depends(optional_profile)]) -> Profile:
    if profile is None:
        raise ApiError(401, "profile_required", "Choose a profile first.")
    return profile


Acting = Annotated[Profile, Depends(current_profile)]
RunId = Annotated[str, Path(pattern=RUN_ID_PATTERN)]


class NewProfile(BaseModel):
    display_name: str = Field(min_length=1, max_length=60)
    role: Role


class ChipBody(BaseModel):
    """Context captured when the overlay opened. Stored only as a bounded excerpt (see agentos.memory.threads)."""
    kind: ChipKind
    text: str = Field(max_length=MAX_CAPTURE_CHARS)


class NewRun(BaseModel):
    goal_text: str = Field(max_length=4000)
    thread_id: str | None = Field(default=None, pattern=RUN_ID_PATTERN)  # contextual memory: the conversation
    context: list[ChipBody] = Field(default_factory=list, max_length=MAX_CHIPS)


class Answer(BaseModel):
    answer: str = Field(max_length=2000)


class DecisionBody(BaseModel):
    decision: Literal["approve", "reject", "edit"]
    payload_hash: str = Field(pattern=HASH_PATTERN)
    reason: str | None = Field(default=None, max_length=500)
    args: dict[str, Any] | None = None


router = APIRouter(prefix="/api")


@router.get("/profiles")
def list_profiles(services: Services) -> JSONResponse:
    return ok([p.to_dict() for p in services.profiles.list()])


@router.post("/profiles")
def create_profile(body: NewProfile, services: Services,
                   acting: Annotated[Profile | None, Depends(optional_profile)]) -> JSONResponse:
    with services.db.transaction():  # two first-run requests at once must not both become Admin
        first = services.profiles.count() == 0
        if not first and (acting is None or not acting.role.can_manage):
            raise ApiError(403, "forbidden", "Only an Admin can add profiles.")
        role = Role.ADMIN if first else body.role
        try:
            profile = services.profiles.create(body.display_name, role)
        except ValueError as exc:
            raise ApiError(422, "validation", str(exc)) from exc
        actor = "setup" if first or acting is None else f"profile:{acting.profile_id}"
        services.audit.append("profile.created", actor=actor, profile_id=profile.profile_id,
                              payload={"display_name": profile.display_name, "role": profile.role.value})
    return ok(profile.to_dict(), 201)


@router.get("/tools")
def list_tools(services: Services) -> JSONResponse:
    tools = []
    for spec in services.catalog:
        entry = spec.to_public()
        entry["risk"] = services.current_policy.effective_tier(spec.name, spec.risk).value
        tools.append(entry)
    return ok(tools)


@router.get("/llm")
def llm_status(services: Services) -> JSONResponse:
    return ok(services.llm_status())


def run_data(services: AppServices, run: RunView, include_outputs: bool = True) -> dict[str, Any]:
    data = run.to_dict(include_outputs)
    data["missing_connectors"] = services.engine.missing_connectors(run) if run.status.value == "PLAN_READY" else []
    if include_outputs:  # W05-B: every real attempt at a side effect (identifiers and statuses only)
        data["action_attempts"] = services.engine.action_attempts(run.run_id)
    return data


def approval_data(services: AppServices, approval: ApprovalView, goals: dict[str, str]) -> dict[str, Any]:
    data = approval.to_dict()
    if approval.run_id not in goals:
        run = services.planning.get_run(approval.run_id)
        goals[approval.run_id] = run.goal_text if run else ""
    data["goal_text"] = goals[approval.run_id]
    return data


def _visible_run(services: AppServices, acting: Profile, run_id: str) -> RunView:
    run = services.planning.get_run(run_id)
    if run is None:
        raise ApiError(404, "not_found", "No run with that ID.")
    if not services.planning.can_view(acting, run):
        raise ApiError(403, "forbidden", "This run belongs to another profile.")
    return run


@router.get("/runs")
def list_runs(services: Services, acting: Acting, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> JSONResponse:
    return ok([run_data(services, r, include_outputs=False) for r in services.planning.list_runs(acting, limit)])


@router.post("/runs")
def submit_goal(body: NewRun, services: Services, acting: Acting) -> JSONResponse:
    if body.thread_id is not None:
        return _submit_in_thread(services, acting, body, body.thread_id)
    if body.context:
        raise ApiError(422, "validation", "Captured context can only be sent with a conversation (thread_id).")
    try:
        run = services.planning.submit_goal(acting, body.goal_text)
    except PlanningError as exc:
        raise ApiError.from_planning(exc) from exc
    return ok(run_data(services, run), 201)


def _submit_in_thread(services: AppServices, acting: Profile, body: NewRun, thread_id: str) -> JSONResponse:
    """A goal inside a conversation: the user turn is recorded and linked to the new run before planning, so the
    planner receives the earlier turns as context. A goal refused before its run exists leaves no turn behind."""
    store = ThreadStore(services.db)
    if store.get(acting.profile_id, thread_id) is None:
        raise ApiError(404, "not_found", "No conversation with that ID.")
    chips = tuple(ContextChip(c.kind, c.text) for c in body.context)
    try:
        checked_turn("user", body.goal_text, chips)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    added: list[Turn] = []

    def record_turn(run_id: str) -> None:
        turn = store.append(acting.profile_id, thread_id, "user", body.goal_text, run_id=run_id, context=chips)
        if turn is None:
            raise LookupError("The conversation was deleted while the goal was submitted.")
        added.append(turn)

    try:
        run = services.planning.submit_goal(acting, body.goal_text, on_created=record_turn)
    except PlanningError as exc:
        raise ApiError.from_planning(exc) from exc
    data = run_data(services, run)
    if added:
        audit_turn(services.audit, acting.profile_id, added[0])
        data["thread_turn"] = added[0].to_dict()
    return ok(data, 201)


@router.get("/runs/{run_id}")
def get_run(run_id: RunId, services: Services, acting: Acting) -> JSONResponse:
    return ok(run_data(services, _visible_run(services, acting, run_id)))


@router.post("/runs/{run_id}/start")
def start_run(run_id: RunId, services: Services, acting: Acting) -> JSONResponse:
    _visible_run(services, acting, run_id)
    try:
        run = services.engine.start(acting, run_id)
    except PlanningError as exc:
        raise ApiError.from_planning(exc) from exc
    return ok(run_data(services, run))


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: RunId, services: Services, acting: Acting) -> JSONResponse:
    _visible_run(services, acting, run_id)
    try:
        run = services.engine.cancel(acting, run_id)
    except PlanningError as exc:
        raise ApiError.from_planning(exc) from exc
    return ok(run_data(services, run))


@router.delete("/runs/{run_id}")
def remove_run(run_id: RunId, services: Services, acting: Acting) -> JSONResponse:
    """Delete one of your own finished runs with its plan, approvals, tool calls and derived memory. Its audit events
    stay (the chain is append-only) and hold only excerpts and metadata."""
    run = _visible_run(services, acting, run_id)
    if run.profile_id != acting.profile_id:
        raise ApiError(403, "forbidden", "Only the person who ran this goal can delete it.")
    try:
        counts = delete_run(services.db, run_id)
    except LookupError as exc:
        raise ApiError(404, "not_found", "No run with that ID.") from exc
    except ValueError as exc:
        raise ApiError(409, "conflict", str(exc)) from exc
    services.audit.append("run.deleted", actor=f"profile:{acting.profile_id}", run_id=run_id,
                          profile_id=acting.profile_id, payload={"removed": counts})
    return ok({"run_id": run_id, "removed": counts})


@router.post("/runs/{run_id}/steps/{step_key}/retry")
def retry_step(run_id: RunId, step_key: Annotated[str, Path(pattern=STEP_KEY_PATTERN)],
               services: Services, acting: Acting) -> JSONResponse:
    _visible_run(services, acting, run_id)
    try:
        run = services.engine.retry_step(acting, run_id, step_key)
    except PlanningError as exc:
        raise ApiError.from_planning(exc) from exc
    return ok(run_data(services, run))


@router.post("/runs/{run_id}/clarifications")
def answer_clarification(run_id: RunId, body: Answer, services: Services, acting: Acting) -> JSONResponse:
    try:
        run = services.planning.answer_clarification(acting, run_id, body.answer)
    except PlanningError as exc:
        raise ApiError.from_planning(exc) from exc
    return ok(run_data(services, run))


@router.get("/audit")
def list_audit(services: Services, acting: Acting,
               run_id: Annotated[str | None, Query(pattern=RUN_ID_PATTERN)] = None,
               limit: Annotated[int, Query(ge=1, le=MAX_AUDIT_LIMIT)] = 200,
               event_type: Annotated[str | None, Query(pattern=r"^[a-z_.]{1,60}$")] = None,
               actor: Annotated[str | None, Query(pattern=r"^[a-z_:0-9]{1,80}$")] = None,
               outcome: Annotated[str | None, Query(pattern=r"^[A-Za-z_]{1,30}$")] = None,
               q: Annotated[str | None, Query(min_length=1, max_length=100)] = None) -> JSONResponse:
    sees_everything = acting.role.can_manage or not acting.role.can_run_tools
    if not sees_everything:
        run = services.planning.get_run(run_id) if run_id else None
        if run is None or run.profile_id != acting.profile_id:
            raise ApiError(403, "forbidden", "Members can view the audit trail of their own runs.")
    events = services.audit.list(run_id=run_id, limit=limit, event_type=event_type, actor=actor, outcome=outcome,
                                 text=q)
    return ok([e.to_dict() for e in events])


@router.post("/audit/verify")
def verify_audit(services: Services, acting: Acting) -> JSONResponse:
    if not (acting.role.can_manage or not acting.role.can_run_tools):
        raise ApiError(403, "forbidden", "Only Admins and Auditors can verify the audit chain.")
    check = services.audit.verify()
    services.audit.append("audit.verified", actor=f"profile:{acting.profile_id}", profile_id=acting.profile_id,
                          payload=check.to_dict())
    return ok(check.to_dict())


@router.get("/approvals")
def list_approvals(services: Services, acting: Acting,
                   status: Annotated[Literal["pending", "approved", "rejected", "expired", "invalidated"] | None,
                                     Query()] = None,
                   run_id: Annotated[str | None, Query(pattern=RUN_ID_PATTERN)] = None,
                   limit: Annotated[int, Query(ge=1, le=200)] = 100) -> JSONResponse:
    services.engine.expire_and_resume()
    sees_everything = acting.role.can_manage or not acting.role.can_run_tools
    owner = None if sees_everything else acting.profile_id
    approvals = services.approvals.list(status=status, run_id=run_id, owner_id=owner, limit=limit)
    goals: dict[str, str] = {}
    return ok([approval_data(services, a, goals) for a in approvals])


@router.get("/approvals/{approval_id}")
def get_approval(approval_id: Annotated[str, Path(pattern=RUN_ID_PATTERN)], services: Services,
                 acting: Acting) -> JSONResponse:
    services.engine.expire_and_resume()
    approval = services.approvals.get(approval_id)
    if approval is None:
        raise ApiError(404, "not_found", "No approval request with that ID.")
    _visible_run(services, acting, approval.run_id)
    return ok(approval_data(services, approval, {}))


@router.post("/approvals/{approval_id}/decision")
def decide_approval(approval_id: Annotated[str, Path(pattern=RUN_ID_PATTERN)], body: DecisionBody,
                    request: Request, services: Services, acting: Acting) -> JSONResponse:
    confirmation = request.headers.get(CONFIRM_HEADER, "")
    confirmed = hmac.compare_digest(confirmation.encode(), body.payload_hash.encode())
    try:
        approval = services.engine.decide(acting, approval_id, body.decision, body.payload_hash, confirmed=confirmed,
                                          reason=body.reason, edited_args=body.args)
    except ApprovalError as exc:
        raise ApiError.from_approval(exc) from exc
    return ok(approval_data(services, approval, {}))


@router.post("/approvals/{approval_id}/request-again")
def request_again(approval_id: Annotated[str, Path(pattern=RUN_ID_PATTERN)], services: Services,
                  acting: Acting) -> JSONResponse:
    """A new request for an expired action with the identical payload. Approving it still needs the native
    confirmation through the decision channel; this route never approves or runs anything."""
    try:
        approval = services.engine.request_again(acting, approval_id)
    except ApprovalError as exc:
        raise ApiError.from_approval(exc) from exc
    return ok(approval_data(services, approval, {}), 201)


def connectors_data(services: AppServices, acting: Profile) -> list[dict[str, Any]]:
    """Connector status for everyone; the Google account address and the client file path only for Admins."""
    tools_by_connector: dict[str, list[str]] = {}
    for spec in services.catalog:
        tools_by_connector.setdefault(spec.connector, []).append(spec.name)
    admin = acting.role.can_manage
    data = []
    for state in services.registry.connector_states():
        entry = {**state.to_dict(), "tools": tools_by_connector.get(state.name, []), "can_connect": False}
        if services.connections is not None and state.name == "google":
            google = services.connections.google
            entry |= {"can_connect": True, "scopes": list(SCOPE_LABELS),
                      "account": google.account() if admin else None,
                      "client_path": google.client_path() if admin else None}
            if not admin and state.ready:
                entry["detail"] = "Connected"
        if services.connections is not None and state.name == "slack":
            entry |= {"can_connect": True, "scopes": list(SLACK_SCOPE_LABELS.values())}
        if services.connections is not None and state.name == "discord":
            entry |= {"can_connect": True}
        if services.connections is not None and state.name == "github" and services.connections.github_sign_in:
            sign_in = services.connections.github_sign_in.status()
            entry |= {"can_connect": True, "user_code": sign_in["user_code"] if admin else None,
                      "verification_uri": sign_in["verification_uri"] if admin else None}
            if sign_in["waiting"] and not admin:
                entry["detail"] = "Waiting for the Admin to finish signing in."
        data.append(entry)
    return data


def _connections(services: AppServices, acting: Profile) -> Connections:
    if not acting.role.can_manage:
        raise ApiError(403, "forbidden", "Only an Admin can connect or disconnect apps.")
    if services.connections is None:
        raise ApiError(409, "unavailable", "Connecting apps is not available in this build.")
    return services.connections


def _audit_connector(services: AppServices, acting: Profile, event: str, connector: str, **details: Any) -> None:
    services.audit.append(event, actor=f"profile:{acting.profile_id}", profile_id=acting.profile_id,
                          payload={"connector": connector, **details})


class GoogleClientBody(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


class DiscordTokenBody(BaseModel):
    token: str = Field(min_length=20, max_length=200, pattern=r"^[A-Za-z0-9._-]+$")


class SlackTokenBody(BaseModel):
    token: str = Field(min_length=20, max_length=300, pattern=r"^[A-Za-z0-9.-]+$")


@router.get("/connectors")
def list_connectors(services: Services, acting: Acting) -> JSONResponse:
    return ok(connectors_data(services, acting))


@router.post("/connectors/google/client")
def set_google_client(body: GoogleClientBody, services: Services, acting: Acting) -> JSONResponse:
    google = _connections(services, acting).google
    try:
        google.set_client_path(body.path)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    _audit_connector(services, acting, "connector.configured", "google")
    return ok(connectors_data(services, acting))


@router.post("/connectors/google/connect")
def connect_google(services: Services, acting: Acting) -> JSONResponse:
    google = _connections(services, acting).google
    try:
        google.start_sign_in()
    except ValueError as exc:
        raise ApiError(409, "not_configured", str(exc)) from exc
    _audit_connector(services, acting, "connector.sign_in_started", "google")
    return ok(connectors_data(services, acting), 202)


@router.post("/connectors/google/disconnect")
def disconnect_google(services: Services, acting: Acting) -> JSONResponse:
    note = _connections(services, acting).google.disconnect()
    _audit_connector(services, acting, "connector.disconnected", "google", revoke_confirmed=note is None)
    return ok({"note": note, "connectors": connectors_data(services, acting)})


@router.post("/connectors/slack/token")
def connect_slack(body: SlackTokenBody, services: Services, acting: Acting) -> JSONResponse:
    connections = _connections(services, acting)
    problem = token_problem(body.token)
    if problem:
        raise ApiError(422, "validation", problem)
    try:
        identity = connections.slack.whoami(token=body.token)
    except ToolError as exc:
        if exc.transient:
            raise ApiError(503, "transient", f"Could not check the token with Slack: {exc.message}") from exc
        raise ApiError(422, "validation", f"Slack did not accept that token: {exc.message}") from exc
    missing = identity.missing_scopes()
    if missing:
        raise ApiError(422, "validation", f"The Slack app is missing these permissions: {', '.join(missing)}. Add them "
                                          "under OAuth & Permissions → Bot Token Scopes, reinstall the app and paste "
                                          "the new token.")
    try:
        connections.write_secret(SLACK_KEY, body.token)
    except Exception as exc:  # Credential Manager refused the write: say so without echoing the token
        raise ApiError(500, "storage", "Windows Credential Manager could not save the token. Try again.") from exc
    remember_workspace(services.db, identity)
    _audit_connector(services, acting, "connector.connected", "slack", team=identity.team, bot=identity.bot,
                     scopes=list(identity.scopes or ()))
    return ok({"bot": identity.bot, "team": identity.team, "private_channels": identity.private_channels,
               "connectors": connectors_data(services, acting)})


@router.post("/connectors/slack/disconnect")
def disconnect_slack(services: Services, acting: Acting) -> JSONResponse:
    connections = _connections(services, acting)
    revoked = connections.slack.revoke()  # PRD FR-INT-12: revoked where the API allows, then deleted
    try:
        connections.delete_secret(SLACK_KEY)
        deleted = True
    except Exception:  # Credential Manager refused: still record what happened, then say so
        deleted = False
    forget_workspace(services.db)
    _audit_connector(services, acting, "connector.disconnected", "slack", revoke_confirmed=revoked is True,
                     token_deleted=deleted)
    if not deleted:
        raise ApiError(500, "storage", "Windows Credential Manager could not remove the Slack token"
                                       f"{' (Slack has already revoked it)' if revoked else ''}. Try Disconnect again.")
    notes = []
    if revoked is False:
        notes.append("Slack did not confirm that the token was revoked; revoke it in the app's OAuth & Permissions "
                     "page to be sure.")
    if connections.read_secret(SLACK_KEY):
        notes.append(f"{SLACK_KEY} is still set in backend/.env; remove it there to disconnect fully.")
    return ok({"note": " ".join(notes) or None, "connectors": connectors_data(services, acting)})


@router.post("/connectors/discord/token")
def connect_discord(body: DiscordTokenBody, services: Services, acting: Acting) -> JSONResponse:
    connections = _connections(services, acting)
    try:
        bot = connections.discord.whoami(token=body.token)
    except ToolError as exc:
        raise ApiError(422, "validation", f"Discord did not accept that token: {exc.message}") from exc
    try:
        connections.write_secret(DISCORD_KEY, body.token)
    except Exception as exc:  # Credential Manager refused the write: say so without echoing the token
        raise ApiError(500, "storage", "Windows Credential Manager could not save the token. Try again.") from exc
    _audit_connector(services, acting, "connector.connected", "discord", bot=bot)
    return ok({"bot": bot, "connectors": connectors_data(services, acting)})


@router.post("/connectors/github/connect")
def connect_github(services: Services, acting: Acting) -> JSONResponse:
    connections = _connections(services, acting)
    if connections.github_sign_in is None:
        raise ApiError(409, "unavailable", "GitHub sign-in is not available in this build.")
    try:
        code = connections.github_sign_in.start()
    except ValueError as exc:
        raise ApiError(409, "not_configured", str(exc)) from exc
    except ToolError as exc:
        raise ApiError(503 if exc.transient else 502, "upstream", exc.message) from exc
    _audit_connector(services, acting, "connector.sign_in_started", "github")
    return ok({**code, "connectors": connectors_data(services, acting)}, 202)


@router.post("/connectors/github/disconnect")
def disconnect_github(services: Services, acting: Acting) -> JSONResponse:
    connections = _connections(services, acting)
    if connections.github_sign_in is not None:
        connections.github_sign_in.cancel()
    try:
        connections.delete_secret(GITHUB_KEY)
    except Exception as exc:
        raise ApiError(500, "storage", "Windows Credential Manager could not remove the GitHub sign-in.") from exc
    _audit_connector(services, acting, "connector.disconnected", "github")
    note = (f"{GITHUB_KEY} is still set in backend/.env; remove it there to disconnect fully. To revoke AgentOS "
            "completely, remove it under GitHub → Settings → Applications.") if connections.read_secret(GITHUB_KEY) \
        else "Disconnected. To revoke AgentOS on GitHub too, remove it under GitHub → Settings → Applications."
    return ok({"note": note, "connectors": connectors_data(services, acting)})


@router.post("/connectors/discord/disconnect")
def disconnect_discord(services: Services, acting: Acting) -> JSONResponse:
    connections = _connections(services, acting)
    connections.delete_secret(DISCORD_KEY)
    _audit_connector(services, acting, "connector.disconnected", "discord")
    still_set = bool(connections.read_secret(DISCORD_KEY))
    note = f"{DISCORD_KEY} is still set in backend/.env; remove it there to disconnect fully." if still_set else None
    return ok({"note": note, "connectors": connectors_data(services, acting)})
