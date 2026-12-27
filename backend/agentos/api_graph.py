"""Graph memory routes: each profile sees the people, channels, meetings, repositories and tasks its own work involved,
how they relate (including relations that have ended), and where each fact came from, and can forget any of them.

Auditors can look but not forget. The audit trail records that an entity was forgotten (its ID, kind and how many
relations went), never its name.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse

from agentos.api import RUN_ID_PATTERN, Acting, ApiError, Services, ok
from agentos.memory.graph_store import KINDS, RELATIONS, Edge, Entity, GraphStore
from agentos.memory.router import refresh_graph

EntityId = Annotated[str, PathParam(pattern=RUN_ID_PATTERN)]
MAX_LIST = 500

graph_router = APIRouter(prefix="/api")


def _relation(store: GraphStore, profile_id: str, entity: Entity, edge: Edge) -> dict[str, object]:
    outgoing = edge.src_id == entity.entity_id
    other = store.get(profile_id, edge.dst_id if outgoing else edge.src_id)
    return {"edge_id": edge.edge_id, "relation": edge.relation, "label": RELATIONS.get(edge.relation, edge.relation),
            "outgoing": outgoing, "other": other.to_dict() if other else None, "current": edge.current,
            "trust": edge.trust, "valid_from": edge.valid_from, "valid_to": edge.valid_to,
            "recorded_at": edge.recorded_at, "last_seen_at": edge.last_seen_at,
            "sources": store.sources(profile_id, edge.edge_id)}


@graph_router.get("/memory/graph")
def list_entities(services: Services, acting: Acting,
                  kind: Annotated[str | None, Query(max_length=20)] = None,
                  q: Annotated[str | None, Query(max_length=200)] = None,
                  limit: Annotated[int, Query(ge=1, le=MAX_LIST)] = 200) -> JSONResponse:
    refresh_graph(services.db, acting.profile_id, own=services.own_addresses())
    store = GraphStore(services.db)
    entities = store.list(acting.profile_id, kind=kind if kind in KINDS else None, q=q, limit=limit)
    return ok({"entities": [{**e.to_dict(), "relations": n} for e, n in entities], "kinds": list(KINDS)})


@graph_router.get("/memory/graph/{entity_id}")
def get_entity(entity_id: EntityId, services: Services, acting: Acting) -> JSONResponse:
    store = GraphStore(services.db)
    entity = store.get(acting.profile_id, entity_id)
    if entity is None:
        raise ApiError(404, "not_found", "Nothing in graph memory with that ID.")
    edges = store.edges(acting.profile_id, entity_id, history=True)
    return ok({"entity": entity.to_dict(), "sources": store.sources(acting.profile_id, entity_id),
               "relations": [_relation(store, acting.profile_id, entity, e) for e in edges]})


@graph_router.delete("/memory/graph/{entity_id}")
def forget_entity(entity_id: EntityId, services: Services, acting: Acting) -> JSONResponse:
    if not acting.role.can_run_tools:
        raise ApiError(403, "forbidden", "Auditors can read memory but cannot change it.")
    store = GraphStore(services.db)
    entity = store.get(acting.profile_id, entity_id)
    if entity is None:
        raise ApiError(404, "not_found", "Nothing in graph memory with that ID.")
    if entity.is_self:
        raise ApiError(400, "invalid", "This is you; it cannot be forgotten. Forget the people or things linked to it.")
    removed = store.forget(acting.profile_id, entity_id)
    if removed is None:
        raise ApiError(404, "not_found", "Nothing in graph memory with that ID.")
    services.audit.append("memory.entity_forgotten", actor=f"profile:{acting.profile_id}",
                          profile_id=acting.profile_id,
                          payload={"entity_id": entity_id, "kind": entity.kind, "relations": removed})
    return ok({"deleted": entity_id, "relations": removed})
