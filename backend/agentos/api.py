"""REST routes under /api. Every response uses the envelope {ok, data} or {ok: false, error: {class, message}}.

The acting profile arrives in the X-AgentOS-Profile header, which the Electron main process forwards.
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agentos.governance import Role
from agentos.orchestration.planner import PlanningError
from agentos.profiles import Profile
from agentos.services import AppServices

PROFILE_HEADER = "x-agentos-profile"
RUN_ID_PATTERN = r"^[0-9a-f]{32}$"
MAX_AUDIT_LIMIT = 500

PLANNING_STATUS = {"validation": 422, "forbidden": 403, "conflict": 409, "not_found": 404}


class ApiError(Exception):
    def __init__(self, status: int, error_class: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.error_class = error_class
        self.message = message

    @classmethod
    def from_planning(cls, error: PlanningError) -> ApiError:
        return cls(PLANNING_STATUS.get(error.error_class, 400), error.error_class, error.message)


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


class NewRun(BaseModel):
    goal_text: str = Field(max_length=4000)


class Answer(BaseModel):
    answer: str = Field(max_length=2000)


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
        entry["risk"] = services.policy.effective_tier(spec.name, spec.risk).value
        tools.append(entry)
    return ok(tools)


@router.get("/llm")
def llm_status(services: Services) -> JSONResponse:
    return ok(services.llm_status())


@router.get("/runs")
def list_runs(services: Services, acting: Acting, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> JSONResponse:
    return ok([r.to_dict() for r in services.planning.list_runs(acting, limit)])


@router.post("/runs")
def submit_goal(body: NewRun, services: Services, acting: Acting) -> JSONResponse:
    try:
        run = services.planning.submit_goal(acting, body.goal_text)
    except PlanningError as exc:
        raise ApiError.from_planning(exc) from exc
    return ok(run.to_dict(), 201)


@router.get("/runs/{run_id}")
def get_run(run_id: RunId, services: Services, acting: Acting) -> JSONResponse:
    run = services.planning.get_run(run_id)
    if run is None:
        raise ApiError(404, "not_found", "No run with that ID.")
    if not services.planning.can_view(acting, run):
        raise ApiError(403, "forbidden", "This run belongs to another profile.")
    return ok(run.to_dict())


@router.post("/runs/{run_id}/clarifications")
def answer_clarification(run_id: RunId, body: Answer, services: Services, acting: Acting) -> JSONResponse:
    try:
        run = services.planning.answer_clarification(acting, run_id, body.answer)
    except PlanningError as exc:
        raise ApiError.from_planning(exc) from exc
    return ok(run.to_dict())


@router.get("/audit")
def list_audit(services: Services, acting: Acting,
               run_id: Annotated[str | None, Query(pattern=RUN_ID_PATTERN)] = None,
               limit: Annotated[int, Query(ge=1, le=MAX_AUDIT_LIMIT)] = 200) -> JSONResponse:
    sees_everything = acting.role.can_manage or not acting.role.can_run_tools
    if not sees_everything:
        run = services.planning.get_run(run_id) if run_id else None
        if run is None or run.profile_id != acting.profile_id:
            raise ApiError(403, "forbidden", "Members can view the audit trail of their own runs.")
    return ok([e.to_dict() for e in services.audit.list(run_id=run_id, limit=limit)])


@router.post("/audit/verify")
def verify_audit(services: Services, acting: Acting) -> JSONResponse:
    if not (acting.role.can_manage or not acting.role.can_run_tools):
        raise ApiError(403, "forbidden", "Only Admins and Auditors can verify the audit chain.")
    check = services.audit.verify()
    services.audit.append("audit.verified", actor=f"profile:{acting.profile_id}", profile_id=acting.profile_id,
                          payload=check.to_dict())
    return ok(check.to_dict())
