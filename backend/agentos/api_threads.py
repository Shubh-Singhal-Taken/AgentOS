"""Contextual memory routes: conversation threads for the Home screen and the hotkey overlay.

Each profile sees and changes only its own threads; another profile's thread answers 404. Auditors are read-only. A
user turn that starts a run is added through goal submission (POST /api/runs with thread_id); these routes let the
app record the agent's replies (and plain user turns). The audit trail holds identifiers, sizes and fingerprints,
never a turn's text or what was captured with it.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agentos.api import RUN_ID_PATTERN, Acting, ApiError, ChipBody, Services, ok
from agentos.memory.threads import (DEFAULT_TURN_LIMIT, MAX_CHIPS, MAX_TITLE_CHARS, MAX_TURN_CHARS, MAX_TURN_LIMIT,
                                    ContextChip, Role, Surface, Thread, ThreadStore, audit_turn)
from agentos.profiles import Profile

ThreadId = Annotated[str, PathParam(pattern=RUN_ID_PATTERN)]
MAX_THREAD_LIST = 100
NOT_FOUND = "No conversation with that ID."

threads_router = APIRouter(prefix="/api")


class NewThread(BaseModel):
    surface: Surface
    title: str | None = Field(default=None, max_length=MAX_TITLE_CHARS)


class NewTurn(BaseModel):
    role: Role
    content: str = Field(min_length=1, max_length=MAX_TURN_CHARS)
    run_id: str | None = Field(default=None, pattern=RUN_ID_PATTERN)
    context: list[ChipBody] = Field(default_factory=list, max_length=MAX_CHIPS)


def _may_change(acting: Profile) -> None:
    """Auditors are read-only: they can read their conversations but not start or change one."""
    if not acting.role.can_run_tools:
        raise ApiError(403, "forbidden", "Auditors can read conversations but cannot change them.")


def _own_thread(store: ThreadStore, acting: Profile, thread_id: str) -> Thread:
    thread = store.get(acting.profile_id, thread_id)
    if thread is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    return thread


@threads_router.post("/threads")
def create_thread(body: NewThread, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    try:
        thread = ThreadStore(services.db).create(acting.profile_id, body.surface, body.title)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    services.audit.append("thread.created", actor=f"profile:{acting.profile_id}", profile_id=acting.profile_id,
                          payload={"thread_id": thread.thread_id, "surface": thread.surface,
                                   "titled": thread.title is not None})
    return ok(thread.to_dict(), 201)


@threads_router.get("/threads")
def list_threads(services: Services, acting: Acting,
                 limit: Annotated[int, Query(ge=1, le=MAX_THREAD_LIST)] = 20) -> JSONResponse:
    return ok([t.to_dict() for t in ThreadStore(services.db).list(acting.profile_id, limit)])


@threads_router.get("/threads/{thread_id}")
def get_thread(thread_id: ThreadId, services: Services, acting: Acting,
               limit: Annotated[int, Query(ge=1, le=MAX_TURN_LIMIT)] = DEFAULT_TURN_LIMIT) -> JSONResponse:
    store = ThreadStore(services.db)
    thread = _own_thread(store, acting, thread_id)
    return ok({"thread": thread.to_dict(),
               "turns": [t.to_dict() for t in store.turns(acting.profile_id, thread_id, limit)]})


@threads_router.post("/threads/{thread_id}/turns")
def add_turn(thread_id: ThreadId, body: NewTurn, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    store = ThreadStore(services.db)
    _own_thread(store, acting, thread_id)
    chips = tuple(ContextChip(c.kind, c.text) for c in body.context)
    try:
        turn = store.append(acting.profile_id, thread_id, body.role, body.content, run_id=body.run_id, context=chips)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    if turn is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    audit_turn(services.audit, acting.profile_id, turn)
    return ok(turn.to_dict(), 201)


@threads_router.delete("/threads/{thread_id}")
def delete_thread(thread_id: ThreadId, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    turns = ThreadStore(services.db).delete(acting.profile_id, thread_id)
    if turns is None:
        raise ApiError(404, "not_found", NOT_FOUND)
    services.audit.append("thread.deleted", actor=f"profile:{acting.profile_id}", profile_id=acting.profile_id,
                          payload={"thread_id": thread_id, "turns": turns})
    return ok({"deleted": thread_id, "turns": turns})
