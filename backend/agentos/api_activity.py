"""Adaptation routes: rate a finished run, read that rating back, and list goals worth suggesting again."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agentos.adaptation import MAX_NOTE, record_feedback, recommendations, run_feedback
from agentos.api import Acting, ApiError, RunId, Services, _visible_run, ok
from agentos.orchestration.states import TERMINAL

activity_router = APIRouter(prefix="/api")


class FeedbackBody(BaseModel):
    rating: Literal["up", "down"]
    note: str = Field(default="", max_length=MAX_NOTE)


@activity_router.post("/runs/{run_id}/feedback")
def rate_run(run_id: RunId, body: FeedbackBody, services: Services, acting: Acting) -> JSONResponse:
    run = _visible_run(services, acting, run_id)
    if run.profile_id != acting.profile_id:
        raise ApiError(403, "forbidden", "Only the person who ran this goal can rate it.")
    if run.status not in TERMINAL:
        raise ApiError(409, "conflict", "Rate a run once it has finished.")
    item = record_feedback(services.db, acting.profile_id, run_id, run.goal_text, body.rating, body.note)
    services.audit.append("run.feedback", actor=f"profile:{acting.profile_id}", run_id=run_id,
                          profile_id=acting.profile_id, payload={"rating": body.rating, "item_id": item.item_id})
    return ok({"rating": body.rating, "note": body.note.strip(), "item_id": item.item_id})


@activity_router.get("/runs/{run_id}/feedback")
def get_rating(run_id: RunId, services: Services, acting: Acting) -> JSONResponse:
    run = _visible_run(services, acting, run_id)
    return ok(run_feedback(services.db, run.profile_id, run_id, run.goal_text))


@activity_router.get("/recommendations")
def list_recommendations(services: Services, acting: Acting) -> JSONResponse:
    return ok(recommendations(services.db, acting.profile_id))
