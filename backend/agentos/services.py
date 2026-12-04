"""Wires the backend services together. Tests build them with an in-memory database, a scripted generator and
fake tools."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from agentos.audit import AuditLog
from agentos.catalog import Catalog, default_catalog
from agentos.credentials import get_secret, load_dev_env
from agentos.db import Database
from agentos.governance import Policy
from agentos.orchestration.approvals import ApprovalService
from agentos.orchestration.executor import ExecutionEngine
from agentos.orchestration.planner import GeneratorFactory, LlmUnavailable, PlanningService
from agentos.orchestration.reasoning import Reasoner, ReasonerFactory
from agentos.profiles import ProfileStore
from agentos.tools.base import CONNECTOR_LABELS, ToolRegistry
from agentos.tools.setup import Connections

LlmStatus = Callable[[], dict[str, Any]]


def _no_reasoner() -> Reasoner:
    raise LlmUnavailable("No AI model is configured, so steps that need writing (agendas, summaries) cannot run.")


def _unconnected(registry: ToolRegistry, catalog: Catalog) -> Callable[[], tuple[str, ...]]:
    used = sorted({spec.connector for spec in catalog})

    def labels() -> tuple[str, ...]:
        ready = registry.ready_connectors()
        return tuple(CONNECTOR_LABELS.get(c, c) for c in used if c not in ready)

    return labels


@dataclass(frozen=True)
class AppServices:
    db: Database
    audit: AuditLog
    profiles: ProfileStore
    catalog: Catalog
    policy: Policy
    planning: PlanningService
    llm_status: LlmStatus
    registry: ToolRegistry
    approvals: ApprovalService
    engine: ExecutionEngine
    connections: Connections | None = None  # connect/disconnect controls; None when connectors are faked in tests

    @classmethod
    def create(cls, db: Database, generator_factory: GeneratorFactory, llm_status: LlmStatus,
               policy: Policy | None = None, catalog: Catalog | None = None, *, registry: ToolRegistry | None = None,
               reasoner_factory: ReasonerFactory | None = None, approvals: ApprovalService | None = None,
               connections: Connections | None = None, synchronous: bool = False) -> AppServices:
        audit = AuditLog(db)
        catalog = catalog or default_catalog()
        policy = policy or Policy.default()
        registry = registry or ToolRegistry()  # nothing connected unless the caller provides connectors
        profiles = ProfileStore(db)
        planning = PlanningService(db, audit, catalog, policy, generator_factory,
                                   unconnected=_unconnected(registry, catalog))
        approvals = approvals or ApprovalService(db, audit, expiry_minutes=policy.approval_expiry_minutes)
        engine = ExecutionEngine(db, audit, catalog, policy, registry, approvals, profiles, planning,
                                 reasoner_factory or _no_reasoner, synchronous=synchronous)
        return cls(db, audit, profiles, catalog, policy, planning, llm_status, registry, approvals, engine,
                   connections)

    @classmethod
    def default(cls) -> AppServices:
        from agentos.llm.providers import LlmSettings, planner_factory, reasoner_factory
        from agentos.tools.setup import build_connectors

        load_dev_env()
        db = Database.open_default()
        registry, connections = build_connectors(db, get_secret)
        return cls.create(
            db,
            planner_factory(LlmSettings.from_env, get_secret),
            lambda: LlmSettings.from_env().status(get_secret),
            registry=registry,
            reasoner_factory=reasoner_factory(LlmSettings.from_env, get_secret),
            connections=connections,
        )
