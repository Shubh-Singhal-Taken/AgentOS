"""Morning brief routes: read and change the person's brief settings, and prepare a brief now."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agentos.api import Acting, ApiError, Services, ok
from agentos.brief import TIME_PATTERN, BriefBusy, BriefRunner, load_brief, save_brief_settings

brief_router = APIRouter(prefix="/api/brief")


def get_runner(request: Request) -> BriefRunner:
    return request.app.state.brief


Runner = Annotated[BriefRunner, Depends(get_runner)]


class BriefBody(BaseModel):
    enabled: bool
    time: str = Field(pattern=TIME_PATTERN.pattern)


@brief_router.get("")
def get_brief(services: Services, acting: Acting) -> JSONResponse:
    return ok(load_brief(services.db, acting.profile_id))


@brief_router.put("")
def put_brief(body: BriefBody, services: Services, acting: Acting) -> JSONResponse:
    if not acting.role.can_run_tools:
        raise ApiError(403, "forbidden", "Auditors can read briefs but cannot set one up.")
    try:
        saved = save_brief_settings(services.db, acting.profile_id, body.enabled, body.time)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    services.audit.append("brief.settings_changed", actor=f"profile:{acting.profile_id}",
                          profile_id=acting.profile_id, payload={"enabled": body.enabled, "time": body.time})
    return ok(saved)


@brief_router.post("/run")
def run_brief(runner: Runner, acting: Acting) -> JSONResponse:
    """Prepare a brief now. In the app this answers 202 at once with a "preparing" record; poll GET /api/brief."""
    try:
        record = runner.run_now(acting)
    except PermissionError as exc:
        raise ApiError(403, "forbidden", str(exc)) from exc
    except BriefBusy as exc:
        raise ApiError(409, "conflict", str(exc)) from exc
    return ok(record, 202 if runner.background else 201)
