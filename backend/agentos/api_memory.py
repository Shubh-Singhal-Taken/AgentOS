"""Semantic Memory routes: each profile views, searches, adds, edits and deletes its own remembered items only.

The audit trail records that an item was added, changed or deleted (its ID and type), never its text.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agentos.api import RUN_ID_PATTERN, Acting, ApiError, Services, ok
from agentos.memory_store import MAX_CONTENT, MEMORY_TYPES, MemoryItem, MemoryStore
from agentos.profiles import Profile
from agentos.services import AppServices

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
    return ok({"items": [i.to_dict() for i in items], "types": list(MEMORY_TYPES), "search_mode": mode})


@memory_router.post("/memory")
def add_memory(body: MemoryBody, services: Services, acting: Acting) -> JSONResponse:
    _may_change(acting)
    store = MemoryStore(services.db)
    if store.find_same(acting.profile_id, body.type, body.content) is not None:
        raise ApiError(409, "conflict", "That is already remembered.")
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
