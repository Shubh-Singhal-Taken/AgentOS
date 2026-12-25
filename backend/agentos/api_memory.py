"""Semantic Memory routes: each profile views, searches, adds, edits and deletes its own remembered items only.

The audit trail records that an item was added, changed or deleted (its ID and type), never its text.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agentos.api import RUN_ID_PATTERN, Acting, ApiError, RunId, Services, _visible_run, ok
from agentos.memory_store import MAX_CONTENT, MEMORY_TYPES, SUGGESTED, MemoryItem, MemoryStore
from agentos.profiles import Profile
from agentos.services import AppServices
from agentos.team import TeamStore

ItemId = Annotated[str, PathParam(pattern=RUN_ID_PATTERN)]
MAX_LIST = 500

memory_router = APIRouter(prefix="/api")


class MemoryBody(BaseModel):
    type: str = Field(max_length=20)
    content: str = Field(min_length=1, max_length=MAX_CONTENT)


def _may_change(acting: Profile) -> None:
    """Auditors are read-only: they can look at their memory but not change what steers planning."""
    if not acting.role.can_run_tools:
        raise ApiError(403, "forbidden", "Auditors can read memory but cannot change it.")


def _audit(services: AppServices, acting: Profile, event: str, item: MemoryItem) -> None:
    services.audit.append(event, actor=f"profile:{acting.profile_id}", profile_id=acting.profile_id,
                          payload={"item_id": item.item_id, "type": item.type})


@memory_router.get("/memory")
def list_memory(services: Services, acting: Acting,
                type: Annotated[str | None, Query(max_length=20)] = None,  # noqa: A002 - the API's field name
                q: Annotated[str | None, Query(max_length=300)] = None,
                limit: Annotated[int, Query(ge=1, le=MAX_LIST)] = 200) -> JSONResponse:
    store = MemoryStore(services.db)
    kind = type if type in MEMORY_TYPES else None
    items, mode = (store.search_with_mode(acting.profile_id, q, memory_type=kind, limit=limit) if q and q.strip()
                   else (store.list(acting.profile_id, memory_type=kind, limit=limit), None))
    suggestions = store.list(acting.profile_id, limit=limit, status=SUGGESTED)
    return ok({"items": [i.to_dict() for i in items], "types": list(MEMORY_TYPES), "search_mode": mode,
               "suggestions": [s.to_dict() for s in suggestions]})


@memory_router.post("/memory")
def add_memory(body: MemoryBody, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    store = MemoryStore(services.db)
    similar = store.find_similar(acting.profile_id, body.type, body.content)
    if similar is not None:
        raise ApiError(409, "conflict", f"Something very similar is already remembered: “{similar.content[:120]}”.")
    try:
        item = store.create(acting.profile_id, body.type, body.content, "manual")
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    _audit(services, acting, "memory.created", item)
    return ok(item.to_dict(), 201)


@memory_router.post("/memory/{item_id}")
def edit_memory(item_id: ItemId, body: MemoryBody, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    try:
        item = MemoryStore(services.db).update(acting.profile_id, item_id, body.type, body.content)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    if item is None:
        raise ApiError(404, "not_found", "No remembered item with that ID.")
    _audit(services, acting, "memory.updated", item)
    return ok(item.to_dict())


@memory_router.delete("/memory/{item_id}")
def delete_memory(item_id: ItemId, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    store = MemoryStore(services.db)
    item = store.get(acting.profile_id, item_id)
    if item is None:
        raise ApiError(404, "not_found", "No remembered item with that ID.")
    if not store.delete(acting.profile_id, item_id):
        raise ApiError(500, "storage", "The item could not be deleted. Try again.")
    _audit(services, acting, "memory.deleted", item)
    return ok({"deleted": item_id})


def _suggestion(store: MemoryStore, acting: Profile, item_id: str) -> MemoryItem:
    item = store.get(acting.profile_id, item_id)
    if item is None or item.status != SUGGESTED:
        raise ApiError(404, "not_found", "No suggestion with that ID.")
    return item


@memory_router.post("/memory/{item_id}/confirm")
def confirm_suggestion(item_id: ItemId, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    store = MemoryStore(services.db)
    _suggestion(store, acting, item_id)
    item = store.confirm(acting.profile_id, item_id)
    if item is None:
        raise ApiError(409, "conflict", "This suggestion was already handled.")
    _audit(services, acting, "memory.confirmed", item)
    return ok(item.to_dict())


@memory_router.post("/memory/{item_id}/dismiss")
def dismiss_suggestion(item_id: ItemId, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    store = MemoryStore(services.db)
    item = _suggestion(store, acting, item_id)
    store.delete(acting.profile_id, item_id)
    _audit(services, acting, "memory.dismissed", item)
    return ok({"dismissed": item_id})


def _own_item(store: MemoryStore, acting: Profile, item_id: str) -> MemoryItem:
    item = store.get(acting.profile_id, item_id)
    if item is None:
        raise ApiError(404, "not_found", "No remembered item with that ID.")
    return item


@memory_router.get("/memory/{item_id}/history")
def memory_history(item_id: ItemId, services: Services, acting: Acting) -> JSONResponse:
    store = MemoryStore(services.db)
    item = _own_item(store, acting, item_id)
    return ok({"item": item.to_dict(), "versions": [v.to_dict() for v in store.history(acting.profile_id, item_id)]})


@memory_router.post("/memory/{item_id}/restore/{version_id}")
def restore_memory(item_id: ItemId, version_id: ItemId, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    store = MemoryStore(services.db)
    _own_item(store, acting, item_id)
    try:
        item = store.restore(acting.profile_id, item_id, version_id)
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    if item is None:
        raise ApiError(404, "not_found", "No such earlier version of this item.")
    _audit(services, acting, "memory.restored", item)
    return ok(item.to_dict())


@memory_router.get("/memory/{item_id}/usage")
def memory_usage(item_id: ItemId, services: Services, acting: Acting) -> JSONResponse:
    store = MemoryStore(services.db)
    _own_item(store, acting, item_id)
    return ok(store.usage(acting.profile_id, item_id))


@memory_router.get("/runs/{run_id}/memory")
def run_memory(run_id: RunId, services: Services, acting: Acting) -> JSONResponse:
    run = _visible_run(services, acting, run_id)
    used = MemoryStore(services.db).used_in_run(run.profile_id, run_id)
    if run.profile_id != acting.profile_id:  # an Admin or Auditor reviewing someone's run: never their memory text
        used = [{"item_id": u["item_id"], "type": u["type"], "forgotten": u["forgotten"]} for u in used]
    return ok(used)


# ---- team directory -------------------------------------------------------------------------------------------

class TeamBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    role: str = Field(default="", max_length=100)
    email: str | None = Field(default=None, max_length=254)
    handle: str | None = Field(default=None, max_length=81)
    timezone: str | None = Field(default=None, max_length=64)
    reports_to: str | None = Field(default=None, pattern=RUN_ID_PATTERN)


def _team_audit(services: AppServices, acting: Profile, event: str, member_id: str) -> None:
    services.audit.append(event, actor=f"profile:{acting.profile_id}", profile_id=acting.profile_id,
                          payload={"member_id": member_id})


@memory_router.get("/team")
def list_team(services: Services, acting: Acting) -> JSONResponse:
    return ok([m.to_dict() for m in TeamStore(services.db).list(acting.profile_id)])


@memory_router.post("/team")
def add_team_member(body: TeamBody, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    try:
        member = TeamStore(services.db).create(acting.profile_id, body.model_dump())
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    _team_audit(services, acting, "team.member_added", member.member_id)
    return ok(member.to_dict(), 201)


@memory_router.post("/team/{member_id}")
def edit_team_member(member_id: ItemId, body: TeamBody, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    try:
        member = TeamStore(services.db).update(acting.profile_id, member_id, body.model_dump())
    except ValueError as exc:
        raise ApiError(422, "validation", str(exc)) from exc
    if member is None:
        raise ApiError(404, "not_found", "No team member with that ID.")
    _team_audit(services, acting, "team.member_updated", member_id)
    return ok(member.to_dict())


@memory_router.delete("/team/{member_id}")
def remove_team_member(member_id: ItemId, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    if not TeamStore(services.db).delete(acting.profile_id, member_id):
        raise ApiError(404, "not_found", "No team member with that ID.")
    _team_audit(services, acting, "team.member_removed", member_id)
    return ok({"deleted": member_id})
