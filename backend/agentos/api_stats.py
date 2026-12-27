"""Stats routes: the person's week (verified work only) and their per-step time estimates."""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agentos.api import Acting, ApiError, Services, ok
from agentos.stats import load_estimates, save_estimates, week_stats

stats_router = APIRouter(prefix="/api/stats")
MAX_ESTIMATES_PER_REQUEST = 50


class EstimatesBody(BaseModel):
    minutes: dict[str, int] = Field(max_length=MAX_ESTIMATES_PER_REQUEST)


@stats_router.get("/week")
def get_week(services: Services, acting: Acting) -> JSONResponse:
    return ok(week_stats(services.db, acting.profile_id, datetime.now(UTC)))


@stats_router.get("/estimates")
def get_estimates(services: Services, acting: Acting) -> JSONResponse:
    return ok(load_estimates(services.db, acting.profile_id))


@stats_router.put("/estimates")
def put_estimates(body: EstimatesBody, services: Services, acting: Acting) -> JSONResponse:
    try:
        saved = save_estimates(services.db, acting.profile_id, body.minutes)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    services.audit.append("stats.estimates_changed", actor=f"profile:{acting.profile_id}",
                          profile_id=acting.profile_id, payload={"tools": sorted(body.minutes)})
    return ok(saved)
